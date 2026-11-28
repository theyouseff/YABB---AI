import { tg } from "./telegram";
import type {
  Adaptive, BarcodeProduct, ChatMessage, Day, DayPlan, MealCreate, PlanMeal, Dish, DishEaten, FavoriteIn, Me, Meal, MeUpdate, Plan, ProfileIn, RecognizeResult, Water, Week, Weight,
  WeightSaved,
} from "./types";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/** Backend manzili. Vercel'da VITE_API_URL (masalan https://1-2-3-4.sslip.io); lokalda bo'sh — shu domen. */
export const API_URL = ((import.meta.env.VITE_API_URL as string | undefined) ?? "").replace(/\/$/, "");

/** Backend qaytargan "/media/..." manzilini to'liq manzilga aylantiradi */
export function assetUrl(url?: string | null): string | null {
  if (!url) return null;
  return url.startsWith("/") ? `${API_URL}${url}` : url;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  // Backend har so'rovda Telegram imzosini tekshiradi
  if (tg?.initData) headers.set("Authorization", `tma ${tg.initData}`);

  let res: Response;
  try {
    res = await fetch(`${API_URL}/api${path}`, { ...init, headers });
  } catch {
    throw new ApiError(0, "Internet aloqasi yo'q. Qayta urinib ko'ring.");
  }
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = typeof body?.detail === "string" ? body.detail : "Xatolik yuz berdi";
    throw new ApiError(res.status, detail);
  }
  return body as T;
}

/** Ratsionni oqim bilan tuzish: har bir taom tayyor bo'lishi bilan onMeal, oxirida to'liq ratsion.
 *  Tayyor variant bo'lsa — natija darhol keladi. */
export async function streamPlan(products: string, onMeal: (m: PlanMeal) => void): Promise<DayPlan> {
  const headers = new Headers({ "Content-Type": "application/json" });
  if (tg?.initData) headers.set("Authorization", `tma ${tg.initData}`);
  let res: Response;
  try {
    res = await fetch(`${API_URL}/api/plan/today/stream`, { method: "POST", headers, body: JSON.stringify({ products }) });
  } catch {
    throw new ApiError(0, "Internet aloqasi yo'q. Qayta urinib ko'ring.");
  }
  if (!res.ok || !res.body) {
    const body = await res.json().catch(() => null);
    throw new ApiError(res.status, typeof body?.detail === "string" ? body.detail : "Xatolik yuz berdi");
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    buf += decoder.decode(value || new Uint8Array(), { stream: !done });
    let nl: number;
    while ((nl = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, nl).trim();
      buf = buf.slice(nl + 1);
      if (!line) continue;
      const ev = JSON.parse(line);
      if (ev.type === "meal") onMeal(ev.meal as PlanMeal);
      else if (ev.type === "plan") return ev.plan as DayPlan;
      else if (ev.type === "error") throw new ApiError(503, ev.detail || "AI vaqtincha ishlamayapti");
    }
    if (done) break;
  }
  throw new ApiError(0, "Javob to'liq kelmadi. Qayta urinib ko'ring.");
}

const json = (method: string, data: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(data),
});

export const api = {
  me: () => request<Me>("/me"),
  updateMe: (data: MeUpdate) => request<Me>("/me", json("PATCH", data)),
  previewPlan: (p: ProfileIn) => request<Plan>("/profile/preview", json("POST", p)),
  saveProfile: (p: ProfileIn) => request<{ me: Me; plan: Plan }>("/profile", json("PUT", p)),
  plan: () => request<DayPlan>("/plan/today"),
  regeneratePlan: () => request<DayPlan>("/plan/today/regenerate", { method: "POST" }),
  planFromProducts: (products: string) => request<DayPlan>("/plan/today/from-products", json("POST", { products })),
  eatPlanMeal: (index: number) => request<{ plan: DayPlan; added: Meal[] }>(`/plan/today/meals/${index}/eat`, { method: "POST" }),
  chatHistory: () => request<ChatMessage[]>("/chat?limit=100"),
  chatSend: (text: string) => request<{ question: ChatMessage; reply: ChatMessage }>("/chat", json("POST", { text })),
  chatClear: () => request<void>("/chat", { method: "DELETE" }),
  day: (date?: string) => request<Day>(`/stats/day${date ? `?day=${date}` : ""}`),
  week: (days = 7) => request<Week>(`/stats/week?days=${days}`),
  /** "Yozish": ovqatni so'z bilan — AI hisoblaydi va o'zi saqlaydi */
  recognizeText: (text: string) => request<RecognizeResult>("/recognize/text", json("POST", { text })),
  /** autoSave=false — ovqat saqlanmaydi, foydalanuvchi "Qancha yedingiz?" da grammni tasdiqlaydi */
  /** hint — foydalanuvchi izohi ("bu manti, 6 ta"): AI shunga tayanib qayta tahlil qiladi */
  recognize: (photo: Blob, autoSave = true, hint?: string) => {
    const form = new FormData();
    form.append("photo", photo, "photo.jpg");
    if (hint?.trim()) form.append("hint", hint.trim().slice(0, 300));
    return request<RecognizeResult>(`/recognize?auto_save=${autoSave}`, { method: "POST", body: form });
  },
  /** Shtrix kod: o'z bazamiz → Open Food Facts. Topilmasa — 404 */
  barcode: (code: string) => request<BarcodeProduct>(`/barcode/${encodeURIComponent(code)}`),
  /** Topilmagan mahsulot yorlig'i: AI o'qiydi va bazaga qo'shadi */
  barcodeLabel: (code: string, photo: Blob) => {
    const form = new FormData();
    form.append("photo", photo, "label.jpg");
    return request<BarcodeProduct>(`/barcode/${encodeURIComponent(code)}/label`, { method: "POST", body: form });
  },
  /** Bazada yo'q: AI internetdan qidiradi va qadoq rasmidan taniydi. Topilmasa — 404 */
  barcodeIdentify: (code: string, frame?: Blob) => {
    const form = new FormData();
    if (frame) form.append("photo", frame, "frame.jpg");
    return request<BarcodeProduct>(`/barcode/${encodeURIComponent(code)}/identify`, { method: "POST", body: form });
  },
  saveMeals: (items: MealCreate[]) => request<Meal[]>("/meals/batch", json("POST", { items })),
  updateMeal: (id: number, data: { grams?: number; name?: string }) =>
    request<Meal>(`/meals/${id}`, json("PATCH", data)),
  deleteMeal: (id: number) => request<void>(`/meals/${id}`, { method: "DELETE" }),

  // Suv
  water: () => request<Water>("/water/today"),
  addWater: (ml: number) => request<Water>("/water", json("POST", { ml })),

  // Vazn
  weight: (days = 90) => request<Weight>(`/weight?days=${days}`),
  saveWeight: (kg: number) => request<WeightSaved>("/weight", json("POST", { kg })),
  adaptive: () => request<Adaptive>("/weight/adaptive"),
  setAdaptive: (enabled: boolean) => request<{ me: Me; adaptive: Adaptive }>("/weight/adaptive", json("PUT", { enabled })),

  // Sevimlilar va retseptlar
  favorites: () => request<Dish[]>("/favorites"),
  addFavorite: (data: FavoriteIn) => request<Dish>("/favorites", json("POST", data)),
  removeFavorite: (id: number) => request<void>(`/favorites/${id}`, { method: "DELETE" }),
  eatFavorite: (id: number) => request<DishEaten>(`/favorites/${id}/eat`, { method: "POST" }),
  recipes: (q = "", limit = 60) =>
    request<Dish[]>(`/recipes?${new URLSearchParams({ q, limit: String(limit) })}`),
  eatRecipe: (key: string) => request<DishEaten>(`/recipes/${encodeURIComponent(key)}/eat`, { method: "POST" }),
};
