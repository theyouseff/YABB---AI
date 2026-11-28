import { useEffect, useState } from "react";
import { api, ApiError } from "./api";
import { IconBell, IconClose, IconDrop, IconScale, IconUndo, MacroDots, MealRow, Sheet, Switch } from "./components";
import { n0 } from "./format";
import { confirmDialog, haptic } from "./telegram";
import type { Me, Meal, MealCreate, RecognizeResult, RecognizedItem, Water, Weight } from "./types";

const errText = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);

/* ---------- Rasm tahlili: jarayon va natija ---------- */
/** preview — rasm (kamera/galereya); text — "Yozish" orqali kiritilgan matn (rasm bo'lmaydi) */
export type AnalyzeState =
  | { stage: "loading"; preview: string | null; text?: string }
  | { stage: "confirm"; preview: string | null; text?: string; result: RecognizeResult }
  | { stage: "done"; preview: string | null; text?: string; result: RecognizeResult }
  | { stage: "error"; preview: string | null; text?: string; message: string };

/** Tahlil oynasining tepasi: rasm yoki yozilgan matn */
function Source({ state, dim }: { state: AnalyzeState; dim?: boolean }) {
  if (state.preview) return <img src={state.preview} alt="" className={dim ? "dim" : ""} />;
  return <blockquote className={`analyzing-text ${dim ? "dim" : ""}`}>«{state.text}»</blockquote>;
}

/* Tahlil kutilayotganda bosqichlar navbat bilan ko'rsatiladi (oxirgisida to'xtaydi) */
const PHASES = ["Rasm o'qilmoqda…", "Ovqat aniqlanmoqda…", "Kaloriya hisoblanmoqda…"];

function AnalyzingPhase() {
  const [i, setI] = useState(0);
  useEffect(() => {
    if (i >= PHASES.length - 1) return;
    const t = setTimeout(() => setI(i + 1), 2500);
    return () => clearTimeout(t);
  }, [i]);
  return <p className="hint pulse">{PHASES[i]}</p>;
}

export function AnalyzeSheet({
  state, onClose, onEdit, onRetry, onConfirm,
}: {
  state: AnalyzeState;
  onClose: () => void;
  onEdit: (m: Meal) => void;
  onRetry: () => void;
  onConfirm: (items: MealCreate[]) => Promise<void>;
}) {
  return (
    <Sheet onClose={onClose}>
      {state.stage === "confirm" && <ConfirmGrams state={state} onConfirm={onConfirm} onCancel={onClose} />}
      {state.stage === "loading" && (
        <div className="analyzing">
          <Source state={state} />
          <p className="analyzing-title">{state.preview ? "Ovqat tahlil qilinmoqda…" : "Kaloriya hisoblanmoqda…"}</p>
          {state.preview && <AnalyzingPhase />}
          <p className="hint">{state.preview ? "Odatda 3–8 soniya" : "Odatda 2–4 soniya"}</p>
        </div>
      )}

      {state.stage === "error" && (
        <div className="analyzing">
          <Source state={state} dim />
          <p className="analyzing-title">{state.message}</p>
          <div className="analyzing-actions">
            <button className="btn" onClick={onRetry}>{state.preview ? "Boshqa rasm tanlash" : "Qayta yozish"}</button>
            <button className="btn secondary" onClick={onClose}>Yopish</button>
          </div>
        </div>
      )}

      {state.stage === "done" && (() => {
        const { result } = state;
        if (!result.is_food || result.saved_meals.length === 0) {
          return (
            <div className="analyzing">
              <Source state={state} dim />
              <p className="analyzing-title">{state.preview ? "Rasmda ovqat topilmadi" : "Ovqat aniqlanmadi"}</p>
              <p className="hint">{state.preview ? "Ovqatni yaqinroqdan, yorug' joyda rasmga olib ko'ring."
                : "Nima va qancha yeganingizni yozing, masalan: 2 ta somsa, 1 piyola choy."}</p>
              <div className="analyzing-actions">
                <button className="btn" onClick={onRetry}>Qayta urinish</button>
              </div>
            </div>
          );
        }
        const added = result.saved_meals.reduce((s, m) => s + m.kcal, 0);
        return (
          <>
            <h2>Qo'shildi</h2>
            <p className="hint" style={{ margin: "0 0 8px" }}>Gramm noto'g'ri bo'lsa — ovqatni bosib tuzating</p>
            {result.saved_meals.map((m) => (
              <MealRow key={m.id} meal={m} onClick={() => onEdit(m)} />
            ))}
            <div className="result-total">
              <span>+{n0(added)} kkal</span>
              <span>
                Bugun: <b>{n0(result.today_totals.kcal)}</b> / {n0(result.goal_kcal)}
              </span>
            </div>
            <button className="btn" onClick={onClose}>Tayyor</button>
            {result.remaining_today <= 5 && (
              <p className="hint" style={{ textAlign: "center" }}>
                Bugun yana {result.remaining_today} ta AI tahlil qilish mumkin
              </p>
            )}
          </>
        );
      })()}
    </Sheet>
  );
}

/* ---------- Grammni tuzatish / o'chirish ---------- */
export function EditMealSheet({
  meal, onClose, onSaved, onDeleted, onError,
}: {
  meal: Meal;
  onClose: () => void;
  onSaved: (m: Meal) => void;
  onDeleted: (id: number) => void;
  onError: (msg: string) => void;
}) {
  const [grams, setGrams] = useState(String(Math.round(meal.grams)));
  const [busy, setBusy] = useState(false);
  const g = Number(grams.replace(",", "."));
  const valid = Number.isFinite(g) && g >= 1 && g <= 5000;
  const kcal = valid ? (meal.kcal_100g * g) / 100 : 0;

  const set = (v: number) => {
    haptic.tap();
    setGrams(String(Math.max(1, Math.min(5000, Math.round(v)))));
  };

  async function save() {
    if (!valid) return;
    setBusy(true);
    try {
      const updated = await api.updateMeal(meal.id, { grams: g });
      haptic.success();
      onSaved(updated);
    } catch (e) {
      haptic.error();
      onError(e instanceof ApiError ? e.message : "Saqlab bo'lmadi");
      setBusy(false);
    }
  }

  async function remove() {
    if (!(await confirmDialog(`"${meal.name}" o'chirilsinmi?`))) return;
    setBusy(true);
    try {
      await api.deleteMeal(meal.id);
      haptic.success();
      onDeleted(meal.id);
    } catch (e) {
      onError(e instanceof ApiError ? e.message : "O'chirib bo'lmadi");
      setBusy(false);
    }
  }

  return (
    <Sheet onClose={onClose}>
      <h2>{meal.name}</h2>
      <p className="hint" style={{ margin: 0 }}>100 g da {n0(meal.kcal_100g)} kkal</p>

      <div className="grams-input">
        <button className="step" onClick={() => set((valid ? g : meal.grams) - 10)}>−</button>
        <input
          inputMode="decimal" value={grams} aria-label="Gramm"
          onChange={(e) => setGrams(e.target.value.replace(/[^\d.,]/g, ""))}
        />
        <button className="step" onClick={() => set((valid ? g : meal.grams) + 10)}>+</button>
      </div>
      <div className="chips">
        {[0.5, 1, 1.5, 2].map((k) => (
          <button key={k} className={`chip ${valid && Math.round(meal.grams * k) === g ? "on" : ""}`}
            onClick={() => set(meal.grams * k)}>
            {k === 1 ? "AI taxmini" : `×${k}`} · {n0(meal.grams * k)} g
          </button>
        ))}
      </div>
      <div className="preview-kcal">
        {valid ? <>= <b>{n0(kcal)} kkal</b></> : "1 dan 5000 gacha son kiriting"}
      </div>

      <button className="btn" disabled={!valid || busy} onClick={save}>Saqlash</button>
      <button className="btn danger" disabled={busy} onClick={remove}>O'chirish</button>
    </Sheet>
  );
}

/* ---------- Bildirishnomalar ---------- */
export function NotificationsSheet({ me, onClose, onSaved, onError }: {
  me: Me;
  onClose: () => void;
  onSaved: (m: Me) => void;
  onError: (msg: string) => void;
}) {
  const [on, setOn] = useState(Boolean(me.summary_enabled));
  const [busy, setBusy] = useState(false);

  async function toggle(v: boolean) {
    haptic.tap();
    setOn(v);
    setBusy(true);
    try {
      onSaved(await api.updateMe({ summary_enabled: v }));
      haptic.success();
    } catch (e) {
      haptic.error();
      setOn(!v);
      onError(errText(e, "Saqlab bo'lmadi"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet onClose={onClose}>
      <h2>Bildirishnomalar</h2>
      <p className="hint sheet-sub">Bot orqali eslatmalar</p>
      <div className="setting-row">
        <span className="setting-icon"><IconBell /></span>
        <span className="setting-text">
          <b>Kun yakuni hisoboti</b>
          <small>har kuni 21:30</small>
        </span>
        <Switch on={on} disabled={busy} onChange={toggle} label="Kun yakuni hisoboti" />
      </div>
      <p className="hint sheet-foot">Kun oxirida yeganlaringiz, me'yor va maslahatlar botga keladi.</p>
    </Sheet>
  );
}

/* ---------- Suv ---------- */
const litres = (ml: number) => `${(ml / 1000).toLocaleString("ru-RU", { maximumFractionDigits: 2 })}`;
export const waterLabel = (w: Water) => `${litres(w.ml)} / ${litres(w.goal_ml)} L`;

export function WaterSheet({ water, fallbackGoal, onClose, onChange, onError }: {
  water: Water | null;
  fallbackGoal: number;
  onClose: () => void;
  onChange: (w: Water) => void;
  onError: (msg: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  const ml = water?.ml ?? 0;
  const goal = water?.goal_ml || fallbackGoal;
  const pct = Math.min(100, (ml / Math.max(1, goal)) * 100);
  const glasses = Math.round(goal / 250);
  const filled = Math.floor(ml / 250);

  async function add(delta: number) {
    haptic.tap();
    setBusy(true);
    try {
      onChange(await api.addWater(delta));
      if (delta > 0) haptic.success();
    } catch (e) {
      haptic.error();
      onError(errText(e, "Saqlab bo'lmadi"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet onClose={onClose}>
      <h2>Suv</h2>
      <p className="hint sheet-sub">Kunlik me'yor: {litres(goal)} L</p>
      <div className="water-hero">
        <span className="water-icon"><IconDrop /></span>
        <b>{litres(ml)}</b><span> / {litres(goal)} L</span>
      </div>
      <div className="bar bar-lg"><i style={{ width: `${pct}%` }} /></div>
      <div className="water-glasses" aria-hidden>
        {Array.from({ length: Math.min(16, glasses) }, (_, i) => <i key={i} className={i < filled ? "on" : ""} />)}
      </div>
      <div className="water-actions">
        <button className="btn" disabled={busy} onClick={() => add(250)}>+250 ml</button>
        <button className="btn" disabled={busy} onClick={() => add(500)}>+500 ml</button>
      </div>
      <button className="btn secondary" disabled={busy || ml <= 0} onClick={() => add(-250)}>
        <IconUndo /> −250 ml
      </button>
    </Sheet>
  );
}

/* ---------- Vazn ---------- */
function Sparkline({ entries }: { entries: Weight["entries"] }) {
  if (entries.length < 2) return null;
  const w = 300;
  const h = 64;
  const ks = entries.map((e) => e.kg);
  const min = Math.min(...ks);
  const max = Math.max(...ks);
  const span = max - min || 1;
  const pts = ks.map((k, i) => [(i / (ks.length - 1)) * w, 6 + (1 - (k - min) / span) * (h - 12)]);
  const line = pts.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  const [lx, ly] = pts[pts.length - 1];
  return (
    <svg className="spark" viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" aria-hidden>
      <polyline points={`0,${h} ${line} ${w},${h}`} className="spark-area" />
      <polyline points={line} className="spark-line" />
      <circle cx={lx} cy={ly} r="4" className="spark-dot" />
    </svg>
  );
}

export function WeightSheet({ me, onClose, onSaved, onError }: {
  me: Me;
  onClose: () => void;
  onSaved: (m: Me) => void;
  onError: (msg: string) => void;
}) {
  const [value, setValue] = useState(me.weight_kg ? String(me.weight_kg) : "");
  const [history, setHistory] = useState<Weight | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.weight(90).then(setHistory).catch(() => undefined);
  }, []);

  const kg = Number(value.replace(",", "."));
  const valid = Number.isFinite(kg) && kg >= 30 && kg <= 300;
  const current = history?.current_kg ?? me.weight_kg;
  const target = history?.target_kg ?? me.target_weight_kg;

  const step = (d: number) => {
    haptic.tap();
    const base = valid ? kg : current ?? 70;
    setValue(String(Math.round(Math.max(30, Math.min(300, base + d)) * 10) / 10));
  };

  async function save() {
    if (!valid) return;
    setBusy(true);
    try {
      const res = await api.saveWeight(kg);
      setHistory(res.weight);
      haptic.success();
      onSaved(res.me);
    } catch (e) {
      haptic.error();
      onError(errText(e, "Saqlab bo'lmadi"));
      setBusy(false);
    }
  }

  return (
    <Sheet onClose={onClose}>
      <h2>Vazn</h2>
      <p className="hint sheet-sub">
        Hozir: {current != null ? `${current} kg` : "—"}{target ? ` · Maqsad: ${target} kg` : ""}
      </p>

      {history && history.entries.length > 1 && (
        <div className="spark-card">
          <Sparkline entries={history.entries} />
          <div className="spark-legend">
            <span>{history.start_kg ?? history.entries[0].kg} kg</span>
            <span><IconScale /> {history.entries[history.entries.length - 1].kg} kg</span>
          </div>
        </div>
      )}

      <div className="grams-input">
        <button className="step" onClick={() => step(-0.1)} aria-label="Kamaytirish">−</button>
        <div className="grams-field">
          <input inputMode="decimal" value={value} aria-label="Vazn, kg"
            onChange={(e) => setValue(e.target.value.replace(/[^\d.,]/g, "").slice(0, 5))} />
          <em>kg</em>
        </div>
        <button className="step" onClick={() => step(0.1)} aria-label="Oshirish">+</button>
      </div>
      <p className="hint sheet-foot">
        {valid ? "Saqlaganingizda kunlik me'yor qayta hisoblanadi" : "Vazn 30–300 kg oralig'ida bo'lishi kerak"}
      </p>
      <button className="btn" disabled={!valid || busy} onClick={save}>{busy ? "Saqlanmoqda…" : "Saqlash"}</button>
    </Sheet>
  );
}


/* ---------- "Yozish": ovqatni so'z bilan kiritish ---------- */
const FOOD_EXAMPLES = ["2 ta somsa", "1 laganda osh", "1 kosa mastava", "yarim non", "1 piyola choy shakarsiz",
  "200 g tovuq ko'kragi", "2 ta tuxum", "1 stakan qatiq"];

export function TextFoodSheet({ initial, onClose, onSubmit }: {
  initial?: string; onClose: () => void; onSubmit: (text: string) => void;
}) {
  const [text, setText] = useState(initial || "");
  const add = (ex: string) => {
    haptic.tap();
    setText((t) => (t.trim() ? `${t.trim().replace(/,$/, "")}, ${ex}` : ex));
  };
  const ready = text.trim().length >= 2;
  return (
    <Sheet onClose={onClose} className="text-food-sheet">
      <h2>Nima yedingiz?</h2>
      <p className="hint">Ovqat va miqdorini yozing — AI kaloriya, oqsil, yog' va uglevodni hisoblab, bugungi ro'yxatga qo'shadi.</p>
      <textarea
        className="products-input" rows={3} maxLength={500} value={text} autoFocus
        placeholder="Masalan: 2 ta somsa, 1 piyola choy shakarsiz"
        onChange={(e) => setText(e.target.value)}
      />
      <div className="products-quick">
        {FOOD_EXAMPLES.map((ex) => (
          <button key={ex} className="chip" onClick={() => add(ex)}>{ex}</button>
        ))}
      </div>
      <button className="btn" disabled={!ready} onClick={() => onSubmit(text.trim())}>Hisoblash</button>
    </Sheet>
  );
}


/* ---------- "Qancha yedingiz?": AI taxminini tasdiqlash ---------- */
const PORTIONS: [string, number][] = [["½", 0.5], ["1", 1], ["1½", 1.5], ["2", 2]];

type Row = { item: RecognizedItem; grams: string; removed: boolean };

function ConfirmGrams({ state, onConfirm, onCancel }: {
  state: Extract<AnalyzeState, { stage: "confirm" }>;
  onConfirm: (items: MealCreate[]) => Promise<void>;
  onCancel: () => void;
}) {
  const [rows, setRows] = useState<Row[]>(() =>
    state.result.items.map((item) => ({ item, grams: String(Math.round(item.suggested_grams || 100)), removed: false })));
  const [busy, setBusy] = useState(false);
  const g = (r: Row) => Math.max(0, Number(r.grams.replace(",", ".")) || 0);
  const kcal = (r: Row) => (r.item.kcal_100g * g(r)) / 100;
  const active = rows.filter((r) => !r.removed && g(r) > 0);
  const total = active.reduce((s, r) => s + kcal(r), 0);
  const update = (i: number, patch: Partial<Row>) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, ...patch } : r)));

  async function save() {
    setBusy(true);
    try {
      await onConfirm(active.map((r) => ({
        name: r.item.name, grams: Math.round(g(r)), kcal_100g: r.item.kcal_100g, protein_100g: r.item.protein_100g,
        fat_100g: r.item.fat_100g, carbs_100g: r.item.carbs_100g, source: "ai", ai_provider: state.result.provider,
        photo: state.result.photo ?? null,
      })));
    } catch {
      setBusy(false);
    }
  }

  return (
    <div className="confirm">
      {state.preview && <img className="confirm-photo" src={state.preview} alt="" />}
      <h2>Qancha yedingiz?</h2>
      <p className="hint">AI taxminini yozib qo'ydi — kerak bo'lsa grammni to'g'rilang.</p>
      {rows.map((r, i) => r.removed ? null : (
        <div className="confirm-item" key={i}>
          <div className="confirm-head">
            <b>{r.item.name}</b>
            <button className="confirm-remove" aria-label="Olib tashlash" onClick={() => { haptic.tap(); update(i, { removed: true }); }}>
              <IconClose />
            </button>
          </div>
          <div className="confirm-grams">
            <button className="step" onClick={() => { haptic.tap(); update(i, { grams: String(Math.max(0, g(r) - 10)) }); }}>−</button>
            <label className="grams-field">
              <input inputMode="decimal" value={r.grams} maxLength={5}
                onChange={(e) => update(i, { grams: e.target.value.replace(/[^\d.,]/g, "") })} />
              <span>g</span>
            </label>
            <button className="step" onClick={() => { haptic.tap(); update(i, { grams: String(g(r) + 10) }); }}>+</button>
          </div>
          <div className="confirm-portions">
            {PORTIONS.map(([label, k]) => {
              const val = Math.round((r.item.suggested_grams || 100) * k);
              return (
                <button key={label} className={`chip ${Math.round(g(r)) === val ? "on" : ""}`}
                  onClick={() => { haptic.tap(); update(i, { grams: String(val) }); }}>
                  {label} porsiya
                </button>
              );
            })}
          </div>
          <div className="confirm-nutri">
            <MacroDots protein={(r.item.protein_100g * g(r)) / 100} fat={(r.item.fat_100g * g(r)) / 100}
              carbs={(r.item.carbs_100g * g(r)) / 100} />
            <span className="confirm-kcal">{n0(kcal(r))} <small>kkal</small></span>
          </div>
        </div>
      ))}
      <button className="btn" disabled={busy || active.length === 0} onClick={save}>
        {busy ? "Saqlanmoqda…" : `Saqlash · +${n0(total)} kkal`}
      </button>
      <button className="btn secondary" disabled={busy} onClick={onCancel}>Bekor qilish</button>
    </div>
  );
}
