"""Ratsion taomlari uchun internetdan HAQIQIY fotolar topadi (AI chizgan rasm emas).

1. Ochiq litsenziyali foto bazalaridan nomzodlar yig'iladi: Pexels (kalit bo'lsa), Openverse
   (Flickr, Wikimedia va b.), Wikimedia Commons.
2. AI nomzodlar nomini taom nomi va masalliqlari bilan solishtirib, eng mosini tanlaydi.
   Hech biri mos kelmasa — yangi qidiruv so'zini taklif qiladi va yana bir marta qidiriladi.
3. Tanlangan foto 3:2 ga kesilib saqlanadi, muallif/litsenziya ma'lumoti yonida (.json) turadi.

Navbat bilan ishlaydi: bir xil taom bir marta qidiriladi, keyin hamma uchun qayta ishlatiladi.
"""
from __future__ import annotations

import asyncio
import io
import json
import logging
import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Optional, Set

import httpx

from .media import dish_image_bytes
from .storage import MediaStore
from urllib.parse import quote

log = logging.getLogger(__name__)

UA = {"User-Agent": "KaloriyaAI/1.0 (calorie tracker; dish photo lookup)"}
OPENVERSE_URL = "https://api.openverse.org/v1/images/"
WIKIMEDIA_URL = "https://commons.wikimedia.org/w/api.php"
PEXELS_URL = "https://api.pexels.com/v1/search"
GENERATE_URL = "https://image.pollinations.ai/prompt/"  # bepul AI rasm generatori (oxirgi zaxira)
GEN_LOGO_CROP = 0.06  # pastki burchakdagi logotipni kesish
MIN_WIDTH = 600

PICK_SYSTEM = """You choose the best REAL food photo for a dish in a home meal-planning app.
You get the dish (Uzbek title, English description, ingredients) and numbered candidate photos (title, source).
Pick the candidate whose title most clearly shows THIS dish or a very close one (same main food),
cooked at HOME: a simple homemade plate or bowl. Prefer titles with "homemade", "home cooked", "breakfast", "lunch".
Reject: restaurant/cafe/hotel/buffet dishes, menus, fancy plating, fast food, paintings, drawings, illustrations,
people, packaging, shops/markets, raw animals, unrelated food, or anything unclear.
Respond ONLY JSON: {"index": <number or -1>, "query": "<if -1: a better 1-3 word English search query>"}"""

VISION_PICK_SYSTEM = """You choose the best REAL food photo for a dish in a HOME meal-planning app.
The image is a grid of numbered candidate photos (big white number in the top-left corner of each tile).
Pick the photo that clearly shows THIS dish (same main food) looking HOMEMADE: a simple home plate or bowl,
appetizing, well lit, the food filling most of the frame.
Reject: restaurant/cafe settings, alcohol or drink bottles, fancy plating, menus, people or hands as the main subject,
paintings, drawings, packaging, raw meat, dark/blurry close-ups, or a different food.
Respond ONLY JSON: {"index": <tile number or -1>, "query": "<if -1: a better 1-3 word English search query>"}"""
MAX_TILES = 9
TILE = (300, 200)

DESCRIBE_SYSTEM = """Describe how this home-cooked dish LOOKS on the plate for an image generator.
One line, max 35 English words: the food, its real colors, main visible ingredients, texture, how it is served.
Translate Uzbek ingredient names. Be accurate to the real dish (e.g. mastava = reddish-brown tomato broth with rice,
beef, carrot, potato, topped with sour cream and herbs). No intro, no quotes, just the description."""

# Sarlavhasida shu so'zlar bo'lsa — uy ovqati emas yoki umuman foto emas
BAD_WORDS = re.compile(
    r"restaurant|ristorante|restoran|cafe|café|caf\u00e9|bistro|hotel|buffet|menu|mcdonald|burger king|kfc|"
    r"painting|still life|museum|institute of art|illustration|drawing|poster|logo|advert|"
    r"market|bazaar|shop|store|supermarket|festival|exhibition|chef|street food|food truck|"
    r"packag|label|book cover|recipe card|screenshot|"
    r"kellogg|chobani|danone|nestl|activia|brand|product shot|serving suggestion|/ sml\.|flavou?r\b|candy",
    re.I,
)
FILLER = re.compile(r"\b(on|in|a|an|the|plate|bowl|served|fresh|freshly|delicious|tasty|healthy|dish|of)\b", re.I)
MISS_TTL = 6 * 3600  # topilmagan taomni 6 soatgacha qayta qidirmaymiz


def query_variants(query: str) -> List[str]:
    """Uzun AI so'zidan qisqa, uy ovqatiga mos qidiruv variantlari:
    "scrambled eggs with spinach, tomatoes on a plate" → "homemade scrambled eggs", "scrambled eggs spinach", ..."""
    q = re.sub(r"\s+", " ", (query or "").lower().replace("homemade", "")).strip(" ,.")
    base = re.split(r"\s+(?:with|and|on|in|served|topped)\s+|,|&", q)[0].strip()
    base = " ".join(FILLER.sub(" ", base).split()[:3]) or q
    words = FILLER.sub(" ", re.sub(r"\b(with|and)\b|,", " ", q)).split()
    short = " ".join(words[:3])
    out: List[str] = []
    noun = base.split()[-1] if base else ""
    extras = re.split(r"\s+with\s+", q, maxsplit=1)
    first_extra = FILLER.sub(" ", re.split(r",|\s+and\s+", extras[1])[0]).split()[:1] if len(extras) > 1 else []
    with_v = f"{noun} with {first_extra[0]}" if noun and first_extra else ""
    for v in (f"homemade {base}", short, base, with_v, noun):
        v = v.strip()
        if v and v not in out:
            out.append(v)
    return out


@dataclass
class Candidate:
    url: str
    title: str
    source: str
    creator: str = ""
    license: str = ""
    page_url: str = ""


@dataclass
class DishRequest:
    rel: str
    query: str
    title: str = ""
    ingredients: str = ""


def _clean(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", text or "")
    text = re.sub(r"^File:", "", text)
    text = re.sub(r"\.(jpe?g|png|webp|tiff?)$", "", text, flags=re.I)
    return text.replace("_", " ").strip()[:120]


class DishImageWorker:
    def __init__(self, store: "MediaStore | Path", http: httpx.AsyncClient, pexels_key: str = "", enabled: bool = True,
                 chain=None):
        self.store = store if isinstance(store, MediaStore) else MediaStore(Path(store))
        self.http = http
        self.pexels_key = pexels_key
        self.enabled = enabled
        self.chain = chain  # FoodRecognizerChain — eng mos fotoni tanlash uchun
        self.queue: "asyncio.Queue[DishRequest]" = asyncio.Queue()
        self.pending: Set[str] = set()
        self.misses: Dict[str, float] = {}  # topilmagan taomlar: rel → vaqt (qayta-qayta qidirmaslik uchun)
        self._task: Optional[asyncio.Task] = None

    # ---------- Navbat ----------
    def exists(self, rel: str) -> bool:
        return self.store.exists(rel)

    def credit(self, rel: str) -> Optional[Dict[str, str]]:
        return self.store.meta(rel)

    def is_pending(self, rel: str) -> bool:
        return rel in self.pending

    def _missed_recently(self, rel: str) -> bool:
        return time.time() - self.misses.get(rel, 0) < MISS_TTL

    def _mark_miss(self, rel: str) -> None:
        self.misses[rel] = time.time()

    def enqueue(self, rel: str, query: str, title: str = "", ingredients: str = "") -> None:
        if (not self.enabled or not query or rel in self.pending or self.exists(rel)
                or self._missed_recently(rel)):
            return
        self.pending.add(rel)
        self.queue.put_nowait(DishRequest(rel, query, title, ingredients))

    def start(self, workers: int = 4) -> None:
        """Bir vaqtda bir nechta taom rasmi qidiriladi — butun ratsion rasmlari bir necha soniyada tayyor."""
        if self.enabled and self._task is None:
            self._tasks = [asyncio.create_task(self._run(), name=f"dish-images-{i}") for i in range(workers)]
            self._task = self._tasks[0]

    async def stop(self) -> None:
        for t in getattr(self, "_tasks", [self._task] if self._task else []):
            t.cancel()
            try:
                await t
            except (asyncio.CancelledError, Exception):
                pass

    async def _run(self) -> None:
        while True:
            req = await self.queue.get()
            try:
                if not self.exists(req.rel) and not await self.fetch(req):
                    log.info("Taomga mos foto topilmadi, AI rasm yaratadi: %s", req.query)
                    if not await self.generate(req):
                        self._mark_miss(req.rel)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Taom fotosini topib bo'lmadi: %s", req.query)
            finally:
                self.pending.discard(req.rel)
            await asyncio.sleep(0.2)  # bepul API'larni ortiqcha yuklamaslik uchun

    # ---------- Qidiruv ----------
    async def fetch(self, req: DishRequest) -> bool:
        query, tried = req.query, set()
        pool: List[Candidate] = []  # barcha urinishlarda topilgan nomzodlar
        for _ in range(3):  # keyingi urinishlar — AI taklif qilgan yangi so'z bilan
            tried.add(query.lower())
            cands = await self.search(query)
            pool += [c for c in cands if c.url not in {x.url for x in pool}]
            if cands:
                index, better, raw = await self.pick(req, cands)
                if index is not None and await self._save(req.rel, cands[index], raw):
                    return True
            else:
                better = None  # qisqa variantlar search() ichida sinab bo'lingan
            if not better or better.lower() in tried:
                break
            query = better
        # Hech biri "mukammal" emas — baribir eng yaqin, ishtahali fotoni tanlaymiz (bo'sh qolmasin)
        if pool:
            index, _, raw = await self.pick(req, pool[:MAX_TILES], relaxed=True)
            if index is not None and await self._save(req.rel, pool[index], raw):
                return True
        return False

    async def search(self, query: str) -> List[Candidate]:
        """Qisqa variantlar bo'yicha (avval "homemade ...") nomzodlar yig'iladi, yomonlari tashlanadi."""
        # Har bir so'z bo'yicha natijalar navbatma-navbat olinadi — bitta so'zning (masalan faqat
        # do'kon mahsulotlari) natijalari hammasini egallab olmasin
        variants = query_variants(query)

        async def safe(coro, variant):
            try:
                return await coro
            except (httpx.HTTPError, ValueError, KeyError) as e:
                log.warning("Foto qidiruvida xato (%s): %r", variant, e)
                return []

        # Barcha so'zlar va manbalar PARALLEL so'raladi (ketma-ket emas) — qidiruv 1-3 soniya
        jobs = []
        for variant in variants:
            sources = [self._openverse(variant), self._wikimedia(variant)]
            if self.pexels_key:
                sources.insert(0, self._pexels(variant))
            jobs.append(asyncio.gather(*(safe(c, variant) for c in sources)))
        per_variant: List[List[Candidate]] = []
        seen: Set[str] = set()
        for found_lists in await asyncio.gather(*jobs):
            found_v: List[Candidate] = []
            for found in found_lists:
                for c in found:
                    if c.url in seen or BAD_WORDS.search(f"{c.title} {c.creator} {c.page_url}"):
                        continue
                    seen.add(c.url)
                    found_v.append(c)
            per_variant.append(found_v)
        results: List[Candidate] = []
        for i in range(max((len(v) for v in per_variant), default=0)):
            results += [v[i] for v in per_variant if i < len(v)]
        return results[:15]

    async def _openverse(self, query: str) -> List[Candidate]:
        r = await self.http.get(OPENVERSE_URL, headers=UA, timeout=20, params={
            "q": query, "page_size": 8, "category": "photograph", "mature": "false",
            "license_type": "commercial",  # tijoriy foydalanishga ruxsat berilgan litsenziyalar
        })
        if r.status_code != 200:
            return []
        out = []
        for it in r.json().get("results", []):
            if (it.get("width") or 0) < MIN_WIDTH:
                continue
            lic = f"CC {it.get('license', '').upper()} {it.get('license_version') or ''}".strip()
            out.append(Candidate(url=it["url"], title=_clean(it.get("title", "")), source=it.get("source", "openverse"),
                                 creator=it.get("creator") or "", license=lic,
                                 page_url=it.get("foreign_landing_url") or ""))
        return out

    async def _wikimedia(self, query: str) -> List[Candidate]:
        r = await self.http.get(WIKIMEDIA_URL, headers=UA, timeout=20, params={
            "action": "query", "format": "json", "generator": "search", "gsrsearch": f"filetype:bitmap {query}",
            "gsrnamespace": 6, "gsrlimit": 7, "prop": "imageinfo", "iiprop": "url|size|extmetadata", "iiurlwidth": 1000,
        })
        if r.status_code != 200:
            return []
        out = []
        for page in sorted(r.json().get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 0)):
            info = (page.get("imageinfo") or [{}])[0]
            if (info.get("width") or 0) < MIN_WIDTH or not info.get("thumburl"):
                continue
            meta = info.get("extmetadata") or {}
            out.append(Candidate(
                url=info["thumburl"], title=_clean(page.get("title", "")), source="wikimedia",
                creator=_clean((meta.get("Artist") or {}).get("value", ""))[:60],
                license=(meta.get("LicenseShortName") or {}).get("value", ""),
                page_url=info.get("descriptionurl", ""),
            ))
        return out

    async def _pexels(self, query: str) -> List[Candidate]:
        r = await self.http.get(PEXELS_URL, headers={"Authorization": self.pexels_key}, timeout=20,
                                params={"query": query, "per_page": 6, "orientation": "landscape"})
        if r.status_code != 200:
            return []
        return [Candidate(url=p["src"]["large"], title=_clean(p.get("alt") or query), source="pexels",
                          creator=p.get("photographer", ""), license="Pexels", page_url=p.get("url", ""))
                for p in r.json().get("photos", [])]

    async def pick(self, req: DishRequest, cands: List[Candidate], relaxed: bool = False):
        """AI eng mos fotoni tanlaydi: avval rasmlarning o'ziga qarab (kollaj), bo'lmasa nomlariga qarab.
        Qaytaradi: (indeks yoki None, yangi qidiruv so'zi yoki None, yuklangan rasm baytlari yoki None)."""
        if self.chain is None or not getattr(self.chain, "providers", None):
            return 0, None, None
        from .ai.base import _extract_json

        def parser(n: int):
            def parse(text: str):
                data = _extract_json(text)
                idx = int(data.get("index", -1))
                return (idx if 0 <= idx < n else None), (str(data.get("query") or "").strip()[:60] or None)
            return parse

        lenient = ("\n\nIMPORTANT: none was perfect before. Be lenient now: choose the closest appetizing photo of "
                   "the same or similar food (e.g. any yogurt bowl for a yogurt dish). Still never pick alcohol, "
                   "paintings or non-food. Return -1 only if no tile shows suitable food.") if relaxed else ""
        dish = (f"Dish: {req.title or req.query}\nLooks like: {req.query}\n"
                f"Ingredients: {req.ingredients or '-'}")

        # 1) Vision: nomzodlarni yuklab, raqamlangan kollaj qilib AI'ga ko'rsatamiz
        raws = await asyncio.gather(*(self._get_image(c.url) for c in cands[:MAX_TILES]))
        shown = [(c, r) for c, r in zip(cands, raws) if r]
        sheet = await asyncio.to_thread(contact_sheet, [r for _, r in shown]) if shown else None
        if sheet:
            listing = "\n".join(f"{i}. {c.title}" for i, (c, _) in enumerate(shown))
            try:
                out = await self.chain.generate(VISION_PICK_SYSTEM + lenient, f"{dish}\n\nTile titles:\n{listing}",
                                                parser(len(shown)), temperature=0.1, timeout_seconds=45,
                                                image=sheet)
                idx, better = out.value
                return idx, better, (shown[idx][1] if idx is not None else None)
            except Exception as e:
                log.warning("AI fotolarni ko'rib tanlay olmadi, nomlar bo'yicha tanlanadi: %r", e)

        # 2) Faqat nomlar bo'yicha
        listing = "\n".join(f"{i}. {c.title} (source: {c.source})" for i, c in enumerate(cands))
        try:
            out = await self.chain.generate(PICK_SYSTEM + lenient, f"{dish}\n\nCandidates:\n{listing}",
                                            parser(len(cands)), temperature=0.1, timeout_seconds=30)
            idx, better = out.value
            return idx, better, None
        except Exception as e:  # AI ishlamasa ham rasm bo'lsin
            log.warning("AI foto tanlay olmadi: %r", e)
            return 0, None, None

    async def generate(self, req: DishRequest) -> bool:
        """Internetda mos foto bo'lmasa — AI taomning realistik rasmini yaratadi (uy sharoitida)."""
        dish = re.sub(r"[^\w\s,'-]", " ", req.query or req.title)[:120].strip()
        looks = await self._describe(req) or dish
        prompt = (f"homemade {looks}, served on a simple plate on a home kitchen table, natural daylight, "
                  f"realistic appetizing food photo, close-up, no text")
        seed = int(dish_seed(req.rel))
        url = GENERATE_URL + quote(prompt)
        try:
            r = await self.http.get(url, timeout=120, follow_redirects=True, params={
                "width": 900, "height": 640, "nologo": "true", "seed": seed, "model": "flux"})
        except httpx.HTTPError as e:
            log.warning("AI rasm yarata olmadi: %r", e)
            return False
        if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image/"):
            log.warning("AI rasm yarata olmadi: HTTP %s", r.status_code)
            return False
        try:
            data = await asyncio.to_thread(dish_image_bytes, r.content, GEN_LOGO_CROP)
        except OSError:
            return False
        await self.store.put(req.rel, data, {"title": dish, "source": "ai", "creator": "", "license": "", "page_url": ""})
        return True

    async def _describe(self, req: DishRequest) -> str:
        """Matn AI taomning tashqi ko'rinishini masalliqlariga qarab aniq tasvirlaydi (rasm to'g'ri chiqishi uchun)."""
        if self.chain is None or not getattr(self.chain, "providers", None):
            return ""

        def parse(text: str) -> str:
            if (text or "").lstrip().startswith(("{", "[")):
                raise ValueError("tavsif o'rniga JSON keldi")
            text = re.sub(r"[^\w\s,'-]", " ", text or "").strip()
            if len(text) < 10:
                raise ValueError("bo'sh tavsif")
            return " ".join(text.split()[:40])

        try:
            out = await self.chain.generate(
                DESCRIBE_SYSTEM,
                f"Dish: {req.title}\nEnglish name: {req.query}\nIngredients: {req.ingredients or '-'}",
                parse, temperature=0.3, timeout_seconds=30, json_output=False)
            return out.value
        except Exception as e:
            log.warning("Taom tasvirini olib bo'lmadi: %r", e)
            return ""

    async def _get_image(self, url: str) -> Optional[bytes]:
        try:
            r = await self.http.get(url, headers=UA, timeout=30, follow_redirects=True)
        except httpx.HTTPError as e:
            log.warning("Foto yuklab bo'lmadi: %r", e)
            return None
        if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image/"):
            return None
        return r.content

    async def _save(self, rel: str, cand: Candidate, raw: Optional[bytes] = None) -> bool:
        raw = raw or await self._get_image(cand.url)
        if not raw:
            return False
        try:
            data = await asyncio.to_thread(dish_image_bytes, raw)
        except OSError:
            return False
        credit = {k: v for k, v in asdict(cand).items() if k in ("title", "source", "creator", "license", "page_url")}
        await self.store.put(rel, data, credit)
        return True


def contact_sheet(raws: List[bytes]) -> Optional[bytes]:
    """Nomzod fotolardan raqamlangan kollaj (3 ustun) — AI bir so'rovda hammasini ko'radi."""
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    tiles = []
    for raw in raws:
        try:
            img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
            tiles.append(ImageOps.fit(img, TILE))
        except Exception:
            tiles.append(None)
    if not any(tiles):
        return None
    cols = 3
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * TILE[0], rows * TILE[1]), "white")
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.load_default(size=44)
    except TypeError:
        font = ImageFont.load_default()
    for i, tile in enumerate(tiles):
        x, y = (i % cols) * TILE[0], (i // cols) * TILE[1]
        if tile is not None:
            sheet.paste(tile, (x, y))
        draw.rectangle((x, y, x + 58, y + 54), fill="black")
        draw.text((x + 12, y + 2), str(i), fill="white", font=font)
        draw.rectangle((x, y, x + TILE[0] - 1, y + TILE[1] - 1), outline="white", width=3)
    buf = io.BytesIO()
    sheet.save(buf, format="JPEG", quality=80)
    return buf.getvalue()


def dish_seed(rel: str) -> int:
    """Bir xil taom uchun bir xil rasm chiqishi uchun barqaror seed."""
    return int.from_bytes(rel.encode()[-6:].ljust(6, b"0"), "big") % 1_000_000
