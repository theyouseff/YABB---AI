import { useCallback, useEffect, useState } from "react";
import { api, ApiError, assetUrl, streamPlan } from "./api";
import { dayTitle, n0 } from "./format";
import {
  DateLine, IconBowl, IconChefHat, IconChevron, IconClock, IconHeart, IconSearch, MacroDots, Photo, Sheet,
} from "./components";
import { confirmDialog, haptic } from "./telegram";
import type { Dish, DishEaten, DayPlan, PlanItem, PlanMeal } from "./types";

const EMOJI = { breakfast: "🌅", lunch: "🍲", dinner: "🌙", snack: "🍎" } as const;

/** Masalliq nomiga qarab kichik belgi */
const INGREDIENT_EMOJI: [RegExp, string][] = [
  [/tuxum|omlet/i, "🥚"], [/tvorog|pishloq|brinza|sir\b/i, "🧀"], [/tovuq|kurka/i, "🍗"], [/baliq|losos|tunets/i, "🐟"],
  [/go'sht|mol|qo'y|kolbasa|bekon/i, "🥩"], [/guruch|palov/i, "🍚"], [/non|lavash|xleb/i, "🍞"],
  [/sut|kefir|yogurt|qatiq|smetana/i, "🥛"], [/olma/i, "🍎"], [/banan/i, "🍌"], [/pomidor/i, "🍅"], [/bodring/i, "🥒"],
  [/kartoshka|kartof/i, "🥔"], [/yong'oq|bodom|pista/i, "🥜"], [/makaron|spagetti|lag'mon/i, "🍝"],
  [/grechka|suli|ovsyan|bo'tqa|yorma/i, "🥣"], [/yog'|moy/i, "🫒"], [/asal/i, "🍯"], [/sabzi/i, "🥕"], [/piyoz/i, "🧅"],
  [/salat|ko'kat|ismaloq|karam|brokkoli/i, "🥬"], [/meva|rezavor|qulupnay/i, "🍓"], [/no'xat|loviya|mosh|yasmiq/i, "🫘"],
];
const ingredientEmoji = (name: string) => INGREDIENT_EMOJI.find(([re]) => re.test(name))?.[1] ?? "🍽";
const errText = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);

// Ratsion ilova ochilganda oldindan yuklanadi va eslab qolinadi — bo'limga kirganda kutish bo'lmaydi
const CACHE_KEY = "plan-cache-v1";
let cached: DayPlan | null = null;
try {
  const raw = localStorage.getItem(CACHE_KEY);
  if (raw) cached = JSON.parse(raw) as DayPlan;
} catch { /* ignore */ }

function localISODate() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

const preloaded = new Set<string>();
function remember(plan: DayPlan) {
  cached = plan;
  // Rasmlar ham oldindan yuklanadi — bo'limga kirganda darhol ko'rinadi
  for (const m of plan.meals) {
    if (m.image_url && !preloaded.has(m.image_url)) {
      preloaded.add(m.image_url);
      new Image().src = assetUrl(m.image_url) ?? "";
    }
  }
  try { localStorage.setItem(CACHE_KEY, JSON.stringify(plan)); } catch { /* ignore */ }
}

function freshCache(): DayPlan | null {
  return cached && cached.date === localISODate() ? cached : null;
}

export function forgetPlan() {
  cached = null;
  try { localStorage.removeItem(CACHE_KEY); } catch { /* ignore */ }
}

let inflight: Promise<DayPlan> | null = null;
/** App ochilishi bilan chaqiriladi: ratsion fonda yuklanadi */
export function prefetchPlan(): Promise<DayPlan> {
  if (!inflight) {
    inflight = api.plan().then((p) => { remember(p); return p; }).finally(() => { inflight = null; });
  }
  return inflight;
}

type State =
  | { kind: "loading"; regenerating?: boolean; fromProducts?: boolean }
  | { kind: "streaming"; prev: DayPlan; meals: PlanMeal[]; fromProducts: boolean }
  | { kind: "ready"; plan: DayPlan }
  | { kind: "error"; message: string };

type Segment = "plan" | "favorites" | "recipes";

export function PlanPage({ onEaten, onError }: { onEaten: (kcal: number) => void; onError: (msg: string) => void }) {
  const [state, setState] = useState<State>(() => {
    const plan = freshCache();
    return plan ? { kind: "ready", plan } : { kind: "loading" };
  });
  const [busyMeal, setBusyMeal] = useState<number | null>(null);
  const [segment, setSegment] = useState<Segment>("plan");
  const [favorites, setFavorites] = useState<Dish[] | null>(null);
  const [recipes, setRecipes] = useState<Dish[] | null>(null);
  const [query, setQuery] = useState("");
  const [listError, setListError] = useState("");
  const [dish, setDish] = useState<Dish | null>(null);
  const [ingredient, setIngredient] = useState<PlanItem | null>(null);
  const [favBusy, setFavBusy] = useState(false);
  const [productsOpen, setProductsOpen] = useState(false);

  const show = useCallback((plan: DayPlan) => { remember(plan); setState({ kind: "ready", plan }); }, []);
  // Sheet'ning BackButton effekti qayta ulanmasligi uchun yopish funksiyalari barqaror
  const closeDish = useCallback(() => setDish(null), []);
  const closeIngredient = useCallback(() => setIngredient(null), []);
  const closeProducts = useCallback(() => setProductsOpen(false), []);

  const load = useCallback(() => {
    // Keshdagi ratsion darhol ko'rinadi, yangisi jimgina tekshiriladi
    if (!freshCache()) setState({ kind: "loading" });
    prefetchPlan()
      .then(show)
      .catch((e) => {
        if (!freshCache()) setState({ kind: "error", message: errText(e, "Yuklab bo'lmadi") });
      });
  }, [show]);

  useEffect(load, [load]);

  // Rasmlar fonda qidirilayotgan bo'lsa — har 2.5 soniyada jimgina yangilaymiz (odatda 3-6 s da tayyor)
  const pendingImages = state.kind === "ready" && state.plan.meals.some((m) => m.image_pending);
  useEffect(() => {
    if (!pendingImages) return;
    let tries = 0;
    const id = setInterval(() => {
      if (++tries > 60) return clearInterval(id);
      api.plan().then((plan) => setState((s) => { if (s.kind !== "ready") return s; remember(plan); return { kind: "ready", plan }; }))
        .catch(() => undefined);
    }, 2500);
    return () => clearInterval(id);
  }, [pendingImages]);

  // Sevimlilar bo'limiga har kirganda yangilanadi
  useEffect(() => {
    if (segment !== "favorites") return;
    setListError("");
    api.favorites().then(setFavorites).catch((e) => setListError(errText(e, "Yuklab bo'lmadi")));
  }, [segment]);

  // Retseptlar: qidiruv biroz kechikib yuboriladi
  useEffect(() => {
    if (segment !== "recipes") return;
    setListError("");
    let alive = true;
    const t = setTimeout(() => {
      api.recipes(query.trim()).then((r) => { if (alive) setRecipes(r); })
        .catch((e) => { if (alive) setListError(errText(e, "Yuklab bo'lmadi")); });
    }, query ? 300 : 0);
    return () => { alive = false; clearTimeout(t); };
  }, [segment, query]);

  /** Sevimli belgisi o'zgarganda barcha ro'yxatlarda bir xil ko'rinsin */
  function syncFavorite(d: Dish, favoriteId: number | null, planIndex?: number) {
    const next = { ...d, favorite_id: favoriteId };
    setFavorites((list) => {
      if (!list) return list;
      const rest = list.filter((x) => x.key !== d.key);
      return favoriteId ? [next, ...rest] : rest;
    });
    setRecipes((list) => list && list.map((x) => (x.key === d.key ? { ...x, favorite_id: favoriteId } : x)));
    setDish((cur) => (cur && cur.key === d.key ? next : cur));
    setState((s) => {
      if (s.kind !== "ready") return s;
      const same = (m: PlanMeal) => m.index === planIndex || (Boolean(d.key) && m.key === d.key);
      const plan = { ...s.plan, meals: s.plan.meals.map((m) => (same(m) ? { ...m, favorite_id: favoriteId } : m)) };
      remember(plan);
      return { kind: "ready", plan };
    });
  }

  async function toggleMealFavorite(m: PlanMeal) {
    if (favBusy) return;
    haptic.tap();
    setFavBusy(true);
    try {
      if (m.favorite_id) {
        await api.removeFavorite(m.favorite_id);
        syncFavorite(dishOf(m), null, m.index);
      } else {
        const d = await api.addFavorite({ plan_index: m.index });
        haptic.success();
        syncFavorite(d, d.favorite_id, m.index);
      }
    } catch (e) {
      haptic.error();
      onError(errText(e, "Saqlab bo'lmadi"));
    } finally {
      setFavBusy(false);
    }
  }

  async function toggleDishFavorite(d: Dish) {
    if (favBusy) return;
    haptic.tap();
    setFavBusy(true);
    try {
      if (d.favorite_id) {
        await api.removeFavorite(d.favorite_id);
        syncFavorite(d, null);
      } else {
        const saved = await api.addFavorite({ recipe_key: d.key });
        haptic.success();
        syncFavorite(saved, saved.favorite_id);
      }
    } catch (e) {
      haptic.error();
      onError(errText(e, "Saqlab bo'lmadi"));
    } finally {
      setFavBusy(false);
    }
  }

  async function eatDish(d: Dish) {
    const res: DishEaten = d.favorite_id ? await api.eatFavorite(d.favorite_id) : await api.eatRecipe(d.key);
    haptic.success();
    setDish(null);
    onEaten(res.added.reduce((s, m) => s + m.kcal, 0));
  }

  /** Yangi ratsion oqim bilan: taomlar birma-bir paydo bo'ladi; tayyor variant bo'lsa — darhol */
  async function streamNew(products: string) {
    if (state.kind !== "ready") return;
    const prev = state.plan;
    setState({ kind: "streaming", prev, meals: [], fromProducts: !!products });
    try {
      const plan = await streamPlan(products, (m) =>
        setState((s) => (s.kind === "streaming" ? { ...s, meals: [...s.meals, m] } : s)));
      show(plan);
      haptic.success();
    } catch (e) {
      haptic.error();
      onError(errText(e, "Ratsion tuzib bo'lmadi"));
      setState({ kind: "ready", plan: prev });
    }
  }

  async function regenerate() {
    if (state.kind !== "ready") return;
    if (!(await confirmDialog("Boshqa ratsion tuzilsinmi? \"Yedim\" belgilari ham yangilanadi."))) return;
    haptic.tap();
    await streamNew("");
  }

  /** "O'zimdagi mahsulotlardan ratsion": AI faqat yozilgan mahsulotlardan tuzadi */
  async function fromProducts(products: string) {
    haptic.tap();
    setProductsOpen(false);
    await streamNew(products);
  }

  async function eat(index: number) {
    setBusyMeal(index);
    try {
      const res = await api.eatPlanMeal(index);
      haptic.success();
      show(res.plan);
      onEaten(res.added.reduce((s, m) => s + m.kcal, 0));
    } catch (e) {
      haptic.error();
      onError(errText(e, "Qo'shib bo'lmadi"));
    } finally {
      setBusyMeal(null);
    }
  }

  const plan = state.kind === "ready" ? state.plan : null;
  const eaten = plan ? plan.meals.filter((m) => m.eaten) : [];
  const eatenKcal = eaten.reduce((s, m) => s + m.kcal, 0);

  return (
    <>
      <div className="header">
        <h1>Ratsion</h1>
        <DateLine pill>{dayTitle(plan?.date ?? localISODate())}</DateLine>
      </div>

      {plan && (
        <div className="card plan-summary">
          <div className="plan-summary-top">
            <div className="figure lg"><small>Bugungi reja</small><b>{n0(plan.total_kcal)}<span> kkal</span></b></div>
            <div className="figure lg end"><small>Yedingiz</small><b>{eaten.length} / {plan.meals.length}</b></div>
          </div>
          <div className="bar plan-progress">
            <i style={{ width: `${Math.min(100, (eatenKcal / Math.max(1, plan.total_kcal)) * 100)}%` }} />
          </div>
          <div className="plan-macros">
            <span><i style={{ background: "var(--protein)" }} />Oqsil {n0(plan.total_protein)} g</span>
            <span><i style={{ background: "var(--fat)" }} />Yog' {n0(plan.total_fat)} g</span>
            <span><i style={{ background: "var(--carbs)" }} />Uglevod {n0(plan.total_carbs)} g</span>
          </div>
        </div>
      )}

      <div className="segments" role="tablist">
        {([
          ["plan", "Reja", null],
          ["favorites", "Sevimlilar", <IconHeart key="i" />],
          ["recipes", "Retseptlar", <IconChefHat key="i" />],
        ] as const).map(([id, label, icon]) => (
          <button
            key={id} role="tab" aria-selected={segment === id} className={`segment ${segment === id ? "on" : ""}`}
            onClick={() => { haptic.tap(); setSegment(id); }}
          >
            {icon}{label}
          </button>
        ))}
      </div>

      {segment === "plan" && (
        state.kind === "loading" ? (
          <>
            <div className="card empty">
              <div className="empty-title pulse">
                {state.fromProducts ? "Mahsulotlaringizdan ratsion tuzilmoqda…"
                  : state.regenerating ? "Yangi variant tuzilmoqda…" : "Sizga mos ratsion tuzilmoqda…"}
              </div>
              <p>Bo'yingiz, vazningiz va maqsadingizga qarab. Odatda 10–30 soniya.</p>
            </div>
            {[0, 1].map((k) => (
              <div className="card plan-meal" key={k}>
                <div className="skeleton plan-sk-photo" />
                <div className="plan-body plan-sk-body">
                  <div className="skeleton sk-line" style={{ width: "60%" }} />
                  <div className="skeleton sk-line" style={{ width: "40%" }} />
                </div>
              </div>
            ))}
          </>
        ) : state.kind === "streaming" ? (
          <>
            <div className="stream-status">
              <span className="stream-dot" />
              {state.fromProducts ? "Mahsulotlaringizdan ratsion tuzilmoqda…" : "Yangi variant tuzilmoqda…"}
              <span className="stream-count">{state.meals.length > 0 ? `${state.meals.length} ta taom tayyor` : ""}</span>
            </div>
            {state.meals.map((m) => (
              <div className="stream-meal" key={`s${m.index}`}>
                <PlanMealCard
                  meal={m} busy={null} favBusy onEat={() => undefined} onFavorite={() => undefined}
                  onItem={(it) => { haptic.tap(); setIngredient(it); }}
                />
              </div>
            ))}
            <div className="card plan-meal">
              <div className="skeleton plan-sk-photo" />
              <div className="plan-body plan-sk-body">
                <div className="skeleton sk-line" style={{ width: "60%" }} />
                <div className="skeleton sk-line" style={{ width: "40%" }} />
              </div>
            </div>
          </>
        ) : state.kind === "error" ? (
          <div className="card empty">
            <p>{state.message}</p>
            <button className="btn" onClick={load}>Qayta urinish</button>
          </div>
        ) : (
          <>
            <button
              className="products-cta" disabled={state.plan.variants_left <= 0}
              onClick={() => { haptic.tap(); setProductsOpen(true); }}
            >
              <span className="products-cta-icon"><IconBowl /></span>
              <span className="products-cta-text">
                <b>O'zimdagi mahsulotlardan ratsion</b>
                <small>{state.plan.variants_left > 0 ? "Uyingizda bor narsalarni yozing — AI shulardan tuzadi"
                  : "Bugungi variantlar tugadi — ertaga qayta urinib ko'ring"}</small>
              </span>
              <IconChevron dir="right" />
            </button>

            {state.plan.products && (
              <div className="products-note">
                <span>Sizdagi mahsulotlardan:</span> {state.plan.products}
              </div>
            )}

            {state.plan.meals.map((m) => (
              <PlanMealCard
                key={m.index} meal={m} busy={busyMeal} favBusy={favBusy}
                onEat={() => eat(m.index)}
                onFavorite={() => toggleMealFavorite(m)}
                onItem={(it) => { haptic.tap(); setIngredient(it); }}
              />
            ))}

            {state.plan.tips.length > 0 && (
              <>
                <div className="section-title">Tezroq natija uchun</div>
                <div className="card">
                  <ul className="plan-tips">
                    {state.plan.tips.map((t, i) => <li key={i}>{t}</li>)}
                  </ul>
                </div>
              </>
            )}

            {state.plan.variants_left > 0 ? (
              <button className="text-btn plan-regen" onClick={regenerate}>
                Boshqa variant · {state.plan.variants_left} ta qoldi
              </button>
            ) : (
              <p className="hint plan-end">Ertaga yangi ratsion tuziladi</p>
            )}
          </>
        )
      )}

      {segment === "favorites" && (
        <DishGrid
          dishes={favorites} error={listError}
          empty={<><div className="icon-circle"><IconHeart /></div><div className="empty-title">Sevimlilar hali yo'q</div><p>Ratsiondagi taomni ♡ bilan belgilang — shu yerda saqlanadi.</p></>}
          onOpen={(d) => { haptic.tap(); setDish(d); }}
          onFavorite={toggleDishFavorite}
        />
      )}

      {segment === "recipes" && (
        <>
          <label className="search">
            <IconSearch />
            <input type="search" value={query} placeholder="Taom yoki masalliq" aria-label="Retsept qidirish"
              onChange={(e) => setQuery(e.target.value.slice(0, 60))} />
          </label>
          <DishGrid
            dishes={recipes} error={listError}
            empty={<><div className="icon-circle"><IconChefHat /></div><div className="empty-title">{query.trim() ? "Hech narsa topilmadi" : "Retseptlar hali yo'q"}</div><p>{query.trim() ? "Boshqa so'z bilan qidirib ko'ring." : "Ratsioningizdagi taomlar shu yerda to'planadi."}</p></>}
            onOpen={(d) => { haptic.tap(); setDish(d); }}
            onFavorite={toggleDishFavorite}
          />
        </>
      )}

      {dish && (
        <DishSheet
          dish={dish} favBusy={favBusy}
          onClose={closeDish}
          onFavorite={() => toggleDishFavorite(dish)}
          onEat={() => eatDish(dish)}
          onError={onError}
        />
      )}
      {ingredient && <IngredientSheet item={ingredient} onClose={closeIngredient} />}
      {productsOpen && <ProductsSheet initial={plan?.products || lastProducts()} onClose={closeProducts} onSubmit={fromProducts} />}
    </>
  );
}

/** Bugungi rejadagi taomni umumiy "Dish" ko'rinishiga o'tkazadi */
function dishOf(m: PlanMeal): Dish {
  return {
    key: m.key, title: m.title, type: m.type, label: m.label, kcal: m.kcal, protein: m.protein, fat: m.fat, carbs: m.carbs,
    items: m.items, steps: m.steps, note: m.note, image_url: m.image_url, image_credit: m.image_credit,
    favorite_id: m.favorite_id ?? null, last_date: null,
  };
}

function HeartButton({ on, disabled, onClick, small }: { on: boolean; disabled?: boolean; onClick: () => void; small?: boolean }) {
  return (
    <button
      className={`heart-btn ${on ? "on" : ""} ${small ? "small" : ""}`} disabled={disabled} aria-pressed={on}
      aria-label={on ? "Sevimlilardan olib tashlash" : "Sevimlilarga qo'shish"}
      onClick={(e) => { e.stopPropagation(); onClick(); }}
    >
      <IconHeart filled={on} />
    </button>
  );
}

function PlanMealCard({ meal: m, busy, favBusy, onEat, onFavorite, onItem }: {
  meal: PlanMeal; busy: number | null; favBusy: boolean; onEat: () => void; onFavorite: () => void; onItem: (it: PlanItem) => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <div className={`card plan-meal ${m.eaten ? "eaten" : ""}`}>
      <div className="plan-photo-wrap">
        <Photo src={m.image_url} emoji={EMOJI[m.type]} className="plan-photo" />
        <div className="plan-chips">
          <span className="plan-chip"><IconClock />{m.label}{m.time ? ` · ${m.time}` : ""}</span>
          {m.eaten && <span className="plan-chip plan-chip-done">✓ Yedingiz</span>}
        </div>
        <HeartButton on={Boolean(m.favorite_id)} disabled={favBusy} onClick={onFavorite} />
        {m.image_credit && <div className="plan-credit">{m.image_credit}</div>}
      </div>

      <div className="plan-body">
        <div className="plan-title-row">
          <div className="plan-meal-title">{m.title}</div>
          <span className="meal-kcal">{n0(m.kcal)}<small>kkal</small></span>
        </div>
        <MacroDots protein={m.protein} fat={m.fat} carbs={m.carbs} />

        <div className="plan-block-title">Masalliqlar</div>
        <ul className="plan-items">
          {m.items.map((it, i) => (
            <li key={i}>
              <button className="plan-item" onClick={() => onItem(it)}>
                <span className="item-emoji" aria-hidden>{ingredientEmoji(it.name)}</span>
                <span className="item-name">{it.name}</span>
                <span className="item-val">{n0(it.grams)} g · {n0(it.kcal)} kkal</span>
                <IconChevron dir="right" />
              </button>
            </li>
          ))}
        </ul>

        {m.steps.length > 0 && (
          <>
            <button className={`plan-recipe-toggle ${open ? "open" : ""}`} aria-expanded={open} onClick={() => { haptic.tap(); setOpen(!open); }}>
              Tayyorlash usuli <IconChevron dir="down" />
            </button>
            {open && (
              <ol className="plan-steps">
                {m.steps.map((st, i) => <li key={i}>{st}</li>)}
              </ol>
            )}
          </>
        )}
        {m.note && <p className="plan-note">{m.note}</p>}

        {!m.eaten && (
          <button className="btn" disabled={busy !== null} onClick={onEat}>
            {busy === m.index ? "Qo'shilmoqda…" : `Yedim · +${n0(m.kcal)} kkal`}
          </button>
        )}
      </div>
    </div>
  );
}

/* ---------- Sevimlilar / retseptlar: ixcham kartalar ---------- */
function DishGrid({ dishes, error, empty, onOpen, onFavorite }: {
  dishes: Dish[] | null; error: string; empty: React.ReactNode; onOpen: (d: Dish) => void; onFavorite: (d: Dish) => void;
}) {
  if (error && !dishes) return <div className="card empty"><p>{error}</p></div>;
  if (!dishes) {
    return (
      <div className="dish-grid">
        {[0, 1, 2, 3].map((k) => <div key={k} className="skeleton dish-sk" />)}
      </div>
    );
  }
  if (dishes.length === 0) return <div className="card empty">{empty}</div>;
  return (
    <div className="dish-grid">
      {dishes.map((d) => (
        <div key={d.key} className="dish-card" role="button" tabIndex={0} onClick={() => onOpen(d)}
          onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onOpen(d); } }}>
          <div className="dish-photo-wrap">
            <Photo src={d.image_url} emoji={EMOJI[d.type]} className="dish-photo" />
            <HeartButton small on={Boolean(d.favorite_id)} onClick={() => onFavorite(d)} />
          </div>
          <div className="dish-info">
            <div className="dish-title">{d.title}</div>
            <div className="dish-sub"><b>{n0(d.kcal)}</b> kkal · {d.label}</div>
          </div>
        </div>
      ))}
    </div>
  );
}

/* ---------- Taom tafsilotlari ---------- */
function DishSheet({ dish: d, favBusy, onClose, onFavorite, onEat, onError }: {
  dish: Dish; favBusy: boolean; onClose: () => void; onFavorite: () => void; onEat: () => Promise<void>; onError: (msg: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  async function eat() {
    setBusy(true);
    try {
      await onEat();
    } catch (e) {
      haptic.error();
      onError(errText(e, "Qo'shib bo'lmadi"));
      setBusy(false);
    }
  }
  return (
    <Sheet onClose={onClose} className="dish-sheet">
      <div className="plan-photo-wrap dish-sheet-photo">
        <Photo src={d.image_url} emoji={EMOJI[d.type]} className="plan-photo" />
        <div className="plan-chips"><span className="plan-chip"><IconClock />{d.label}</span></div>
        <HeartButton on={Boolean(d.favorite_id)} disabled={favBusy} onClick={onFavorite} />
        {d.image_credit && <div className="plan-credit">{d.image_credit}</div>}
      </div>
      <div className="plan-title-row">
        <h2 className="plan-meal-title">{d.title}</h2>
        <span className="meal-kcal">{n0(d.kcal)}<small>kkal</small></span>
      </div>
      <MacroDots protein={d.protein} fat={d.fat} carbs={d.carbs} />

      {d.items.length > 0 && (
        <>
          <div className="plan-block-title">Masalliqlar</div>
          <ul className="plan-items">
            {d.items.map((it, i) => (
              <li key={i} className="plan-item static">
                <span className="item-emoji" aria-hidden>{ingredientEmoji(it.name)}</span>
                <span className="item-name">{it.name}</span>
                <span className="item-val">{n0(it.grams)} g · {n0(it.kcal)} kkal</span>
              </li>
            ))}
          </ul>
        </>
      )}
      {d.steps.length > 0 && (
        <>
          <div className="plan-block-title">Tayyorlash usuli</div>
          <ol className="plan-steps">{d.steps.map((st, i) => <li key={i}>{st}</li>)}</ol>
        </>
      )}
      {d.note && <p className="plan-note">{d.note}</p>}

      <button className="btn dish-eat" disabled={busy} onClick={eat}>
        {busy ? "Qo'shilmoqda…" : `Yedim · +${n0(d.kcal)} kkal`}
      </button>
      {d.favorite_id && (
        <button className="btn danger" disabled={favBusy} onClick={onFavorite}>Sevimlilardan olib tashlash</button>
      )}
    </Sheet>
  );
}

/* ---------- Bitta masalliq ---------- */
function IngredientSheet({ item, onClose }: { item: PlanItem; onClose: () => void }) {
  return (
    <Sheet onClose={onClose}>
      <div className="ingredient-head">
        <span className="ingredient-emoji" aria-hidden>{ingredientEmoji(item.name)}</span>
        <div>
          <h2>{item.name}</h2>
          <p className="hint" style={{ margin: 0 }}>{n0(item.grams)} g · {n0(item.kcal)} kkal</p>
        </div>
      </div>
      <div className="card stats3 inset">
        <div className="stat"><small className="mdot"><i style={{ background: "var(--protein)" }} />Oqsil</small><b>{n0(item.p)}<span> g</span></b></div>
        <div className="stat"><small className="mdot"><i style={{ background: "var(--fat)" }} />Yog'</small><b>{n0(item.f)}<span> g</span></b></div>
        <div className="stat"><small className="mdot"><i style={{ background: "var(--carbs)" }} />Uglevod</small><b>{n0(item.c)}<span> g</span></b></div>
      </div>
      {item.grams > 0 && (
        <p className="hint sheet-foot">100 g da {n0((item.kcal / item.grams) * 100)} kkal</p>
      )}
      <button className="btn secondary" onClick={onClose}>Yopish</button>
    </Sheet>
  );
}


/* ---------- O'zimdagi mahsulotlardan ratsion ---------- */
const PRODUCTS_KEY = "my-products-v1";
const QUICK_PRODUCTS = ["Tuxum", "Tovuq", "Mol go'shti", "Guruch", "Grechka", "Kartoshka", "Makaron", "Non",
  "Tvorog", "Qatiq", "Sut", "Pomidor", "Bodring", "Sabzi", "Piyoz", "Olma", "Banan", "Yong'oq"];

function lastProducts(): string {
  try { return localStorage.getItem(PRODUCTS_KEY) || ""; } catch { return ""; }
}

function ProductsSheet({ initial, onClose, onSubmit }: {
  initial: string; onClose: () => void; onSubmit: (products: string) => void;
}) {
  const [text, setText] = useState(initial);
  const list = text.split(/[,\n]/).map((x) => x.trim().toLowerCase()).filter(Boolean);
  const has = (p: string) => list.includes(p.toLowerCase());
  const toggle = (p: string) => {
    haptic.tap();
    setText((prev) => {
      const items = prev.split(/[,\n]/).map((x) => x.trim()).filter(Boolean);
      const on = items.some((x) => x.toLowerCase() === p.toLowerCase());
      return (on ? items.filter((x) => x.toLowerCase() !== p.toLowerCase()) : [...items, p]).join(", ");
    });
  };
  const ready = text.trim().length >= 3;
  const submit = () => {
    const value = text.split(/[,\n]/).map((x) => x.trim()).filter(Boolean).join(", ");
    try { localStorage.setItem(PRODUCTS_KEY, value); } catch { /* ignore */ }
    onSubmit(value);
  };
  return (
    <Sheet onClose={onClose} className="products-sheet">
      <h2>O'zimdagi mahsulotlar</h2>
      <p className="hint">Uyingizda bor mahsulotlarni yozing (vergul bilan). AI bugungi ratsionni faqat shulardan tuzadi — tuz, ziravor va yog' hisobga kirmaydi.</p>
      <textarea
        className="products-input" rows={4} maxLength={500} value={text} autoFocus
        placeholder="Masalan: tuxum, tovuq, guruch, kartoshka, pomidor, qatiq, olma"
        onChange={(e) => setText(e.target.value)}
      />
      <div className="products-quick">
        {QUICK_PRODUCTS.map((p) => (
          <button key={p} className={`chip ${has(p) ? "on" : ""}`} onClick={() => toggle(p)}>{p}</button>
        ))}
      </div>
      <button className="btn" disabled={!ready} onClick={submit}>Ratsion tuzish</button>
      <p className="hint products-foot">Bu bugungi variantlardan biri hisoblanadi.</p>
    </Sheet>
  );
}
