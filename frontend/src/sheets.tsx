import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";
import { IconBarcode, IconBell, IconBottle, IconCamera, IconClose, IconGlass, IconSliders, IconDrop, IconScale, IconUndo, MacroDots, MealRow, Sheet, Switch } from "./components";
import { n0 } from "./format";
import { confirmDialog, haptic } from "./telegram";
import type { Adaptive, Me, Meal, MealCreate, RecognizeResult, RecognizedItem, Water, Weight } from "./types";

const errText = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);

/* ---------- Rasm tahlili: jarayon va natija ---------- */
/** preview — rasm (kamera/galereya/mahsulot rasmi); text — "Yozish" orqali kiritilgan matn;
 *  barcode — shtrix kod orqali qo'shilganda (preview bo'lsa — yorliq rasmi) */
type Base = { preview: string | null; text?: string; barcode?: string };
export type AnalyzeState =
  | (Base & { stage: "loading"; hint?: string; searching?: boolean })
  | (Base & { stage: "confirm"; result: RecognizeResult })
  | (Base & { stage: "done"; result: RecognizeResult })
  | (Base & { stage: "error"; message: string })
  | (Base & { stage: "missing"; barcode: string });

/** Tahlil oynasining tepasi: rasm, shtrix kod yoki yozilgan matn */
function Source({ state, dim }: { state: AnalyzeState; dim?: boolean }) {
  if (state.preview) return <img src={state.preview} alt="" className={dim ? "dim" : ""} />;
  if (state.barcode) {
    return (
      <div className={`analyzing-code ${dim ? "dim" : ""}`}>
        <IconBarcode />
        <span>{state.barcode}</span>
      </div>
    );
  }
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
  state, onClose, onEdit, onRetry, onConfirm, onReanalyze, onLabel, onPhoto,
}: {
  state: AnalyzeState;
  onClose: () => void;
  onEdit: (m: Meal) => void;
  onRetry: () => void;
  onConfirm: (items: MealCreate[]) => Promise<void>;
  onReanalyze?: (hint: string) => void;
  /** Shtrix kod topilmadi: yorliqni rasmga olish / ovqatni oddiy rasmga olish */
  onLabel?: (code: string) => void;
  onPhoto?: () => void;
}) {
  const isLabel = !!state.barcode && !!state.preview && state.stage === "loading";
  const searching = state.stage === "loading" && !!state.searching;
  const loadingTitle = state.barcode
    ? isLabel ? "Yorliq o'qilmoqda…" : searching ? "AI internetdan qidirmoqda…" : "Mahsulot qidirilmoqda…"
    : state.preview ? "Ovqat tahlil qilinmoqda…" : "Kaloriya hisoblanmoqda…";
  const loadingHint = searching ? "Bazada yo'q ekan — AI internet va qadoq rasmi bo'yicha topadi, 5–20 soniya"
    : state.barcode && !isLabel ? "Odatda 1–2 soniya"
    : state.preview ? "Odatda 3–8 soniya" : "Odatda 2–4 soniya";
  return (
    <Sheet onClose={onClose}>
      {state.stage === "confirm" && (
        <ConfirmGrams state={state} onConfirm={onConfirm} onCancel={onClose} onReanalyze={onReanalyze} onLabel={onLabel} />
      )}
      {state.stage === "loading" && (
        <div className="analyzing">
          <Source state={state} />
          <p className="analyzing-title">{loadingTitle}</p>
          {state.hint && <p className="hint">Izoh: «{state.hint}»</p>}
          {state.preview && !state.barcode && <AnalyzingPhase />}
          <p className="hint">{loadingHint}</p>
        </div>
      )}

      {state.stage === "missing" && (
        <div className="analyzing">
          <Source state={state} dim />
          <p className="analyzing-title">Bu mahsulot bazada yo'q</p>
          <p className="hint">
            Qadoqdagi ozuqaviy qiymat jadvalini rasmga oling — AI uni o'qib, bazaga qo'shadi.
            Keyingi safar bu kod darhol topiladi.
          </p>
          <div className="analyzing-actions">
            {onLabel && <button className="btn" onClick={() => onLabel(state.barcode)}>
              <IconCamera /> Yorliqni rasmga olish
            </button>}
            {onPhoto && <button className="btn secondary" onClick={onPhoto}>Mahsulotni o'zini rasmga olish</button>}
            <button className="btn secondary" onClick={onClose}>Yopish</button>
          </div>
        </div>
      )}

      {state.stage === "error" && (
        <div className="analyzing">
          <Source state={state} dim />
          <p className="analyzing-title">{state.message}</p>
          <div className="analyzing-actions">
            <button className="btn" onClick={onRetry}>
              {state.barcode ? "Qayta skanerlash" : state.preview ? "Boshqa rasm tanlash" : "Qayta yozish"}
            </button>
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

const CUSTOM_ML = [100, 150, 330, 750];

const reducedMotion = () => typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

/** Qiymat o'zgarganda unga silliq yetib boradi (ease-out, ~0.9 s) — raqam, halqa va suv sathi uchun */
function useTween(target: number, ms = 900) {
  const [value, setValue] = useState(target);
  const current = useRef(target);
  useEffect(() => {
    if (reducedMotion()) { current.current = target; setValue(target); return; }
    const from = current.current;
    if (from === target) return;
    const start = performance.now();
    let raf = 0;
    const step = (t: number) => {
      const k = Math.min(1, (t - start) / ms);
      const eased = 1 - Math.pow(1 - k, 3);
      current.current = from + (target - from) * eased;
      setValue(current.current);
      if (k < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [target, ms]);
  return value;
}

export function WaterSheet({ me, water, fallbackGoal, onClose, onChange, onMe, onError }: {
  me: Me;
  water: Water | null;
  fallbackGoal: number;
  onClose: () => void;
  onChange: (w: Water) => void;
  onMe: (m: Me) => void;
  onError: (msg: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [custom, setCustom] = useState<string | null>(null);  // "Boshqa" miqdor (ml)
  const [reminder, setReminder] = useState(me.water_reminder);
  const [burst, setBurst] = useState<{ id: number; text: string } | null>(null);  // "+250 ml" uchib chiqadi
  const ml = water?.ml ?? 0;
  const goal = water?.goal_ml || fallbackGoal;
  const shownMl = useTween(ml);
  const pct = Math.min(1, shownMl / Math.max(1, goal));
  const glassesGoal = Math.max(1, Math.round(goal / 250));
  const glasses = Math.floor(ml / 250);
  const pills = Math.min(16, glassesGoal);
  const pillsOn = Math.min(pills, Math.round((glasses / glassesGoal) * pills));
  const customMl = Math.round(Number((custom ?? "").replace(",", ".")) || 0);
  const customOk = customMl >= 10 && customMl <= 1000;

  async function add(delta: number) {
    haptic.tap();
    setBusy(true);
    const before = water;
    // Darhol ko'rsatamiz (server javobini kutmasdan) — animatsiya bosish bilan boshlanadi
    if (before) onChange({ ...before, ml: Math.max(0, before.ml + delta) });
    if (delta > 0) setBurst({ id: Date.now(), text: delta >= 1000 ? `+${delta / 1000} L` : `+${delta} ml` });
    try {
      onChange(await api.addWater(delta));
      if (delta > 0) haptic.success();
      setCustom(null);
    } catch (e) {
      if (before) onChange(before);
      haptic.error();
      onError(errText(e, "Saqlab bo'lmadi"));
    } finally {
      setBusy(false);
    }
  }

  async function toggleReminder(v: boolean) {
    haptic.tap();
    setReminder(v);
    try {
      onMe(await api.updateMe({ water_reminder: v }));
    } catch (e) {
      setReminder(!v);
      onError(errText(e, "Saqlab bo'lmadi"));
    }
  }

  return (
    <Sheet onClose={onClose} className="water-sheet">
      <div className="water-head">
        <span className="water-tile"><IconDrop /></span>
        <div className="water-title">
          <h2>Suv</h2>
          <p className="hint">Me'yor: {litres(goal)} L</p>
        </div>
        <div className="water-bell">
          <IconBell />
          <span>Eslatma</span>
          <Switch on={reminder} onChange={toggleReminder} label="Suv ichish eslatmasi" />
        </div>
      </div>

      <WaterRing pct={pct} ml={Math.round(shownMl / 10) * 10} goal={goal} burst={burst} />

      <div className="water-quick">
        <button className="water-btn primary" disabled={busy} onClick={() => add(250)}><IconGlass /><span>+250 ml</span></button>
        <button className="water-btn" disabled={busy} onClick={() => add(500)}><IconBottle /><span>+500 ml</span></button>
        <button className="water-btn" disabled={busy} onClick={() => add(1000)}><IconBottle /><span>+1 L</span></button>
        <button className={`water-btn ${custom !== null ? "on" : ""}`} disabled={busy}
          onClick={() => { haptic.tap(); setCustom(custom === null ? "" : null); }}>
          <IconSliders /><span>Boshqa</span>
        </button>
      </div>

      {custom !== null && (
        <div className="water-custom">
          <div className="water-custom-row">
            <label className="grams-field">
              <input inputMode="numeric" autoFocus value={custom} maxLength={4} placeholder="200"
                onChange={(e) => setCustom(e.target.value.replace(/\D/g, ""))}
                onKeyDown={(e) => { if (e.key === "Enter" && customOk) add(customMl); }} />
              <span>ml</span>
            </label>
            <button className="btn" disabled={busy || !customOk} onClick={() => add(customMl)}>Qo'shish</button>
          </div>
          <div className="confirm-portions">
            {CUSTOM_ML.map((v) => (
              <button key={v} className="chip" onClick={() => { haptic.tap(); setCustom(String(v)); }}>{v} ml</button>
            ))}
          </div>
        </div>
      )}

      <div className="water-today">
        <div>
          <small>Bugun ichilgan</small>
          <b>{litres(ml)} L</b>
        </div>
        <div className="water-pills" aria-hidden>
          {Array.from({ length: pills }, (_, i) => (
            <i key={i} className={i < pillsOn ? "on" : ""} style={{ transitionDelay: `${i * 35}ms`, animationDelay: `${i * 35}ms` }} />
          ))}
        </div>
        <span className="water-count">{glasses} / {glassesGoal} stakan</span>
      </div>

      <button className="btn secondary water-undo" disabled={busy || ml <= 0} onClick={() => add(-Math.min(250, ml))}>
        <IconUndo /> −250 ml
      </button>
    </Sheet>
  );
}

/** Halqa: to'q sariq progress yoyi + ichida to'lqinli suv sathi */
function WaterRing({ pct, ml, goal, burst }: {
  pct: number; ml: number; goal: number; burst?: { id: number; text: string } | null;
}) {
  const C = 120, R = 104, INNER = 88;
  const len = 2 * Math.PI * R;
  const angle = -Math.PI / 2 + pct * 2 * Math.PI;
  const dot = { x: C + R * Math.cos(angle), y: C + R * Math.sin(angle) };
  // Suv sathi: ichki doira pastidan pct bo'yicha (bo'sh bo'lsa ham ozgina to'lqin ko'rinadi)
  const level = C + INNER - Math.max(0.06, pct) * INNER * 2;
  const wave = (amp: number) =>
    `M0 ${level} q 30 ${-amp} 60 0 t 60 0 t 60 0 t 60 0 t 60 0 t 60 0 t 60 0 t 60 0 V 260 H 0 Z`;
  return (
    <div className="water-ring">
      <svg viewBox="0 0 240 240" aria-hidden>
        <defs>
          <linearGradient id="wr-arc" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#ffa046" />
            <stop offset="1" stopColor="#ff6a00" />
          </linearGradient>
          <linearGradient id="wr-water" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#ff9a3c" />
            <stop offset="1" stopColor="#c24a00" />
          </linearGradient>
          <clipPath id="wr-clip"><circle cx={C} cy={C} r={INNER} /></clipPath>
          <filter id="wr-glow" x="-30%" y="-30%" width="160%" height="160%">
            <feGaussianBlur stdDeviation="5" result="b" />
            <feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge>
          </filter>
        </defs>
        <circle cx={C} cy={C} r={INNER} className="wr-inner" />
        <g clipPath="url(#wr-clip)">
          <path d={wave(9)} className="wr-wave back" />
          <path d={wave(12)} className="wr-wave" fill="url(#wr-water)" />
          {pct > 0.08 && [[95, 0], [128, 1.2], [150, 0.6], [112, 2]].map(([x, delay], i) => (
            <circle key={i} cx={x} cy={C + INNER - 10} r={i % 2 ? 2.5 : 4} className="wr-bubble"
              style={{ animationDelay: `${delay}s`, ["--rise" as string]: `${Math.max(10, C + INNER - level - 14)}px` }} />
          ))}
        </g>
        <circle cx={C} cy={C} r={R} className="wr-track" />
        {pct > 0 && (
          <>
            <circle cx={C} cy={C} r={R} className="wr-arc" stroke="url(#wr-arc)" filter="url(#wr-glow)"
              strokeDasharray={`${len * pct} ${len}`} transform={`rotate(-90 ${C} ${C})`} />
            <circle cx={dot.x} cy={dot.y} r="9" className="wr-dot-halo" />
            <circle cx={dot.x} cy={dot.y} r="5" className="wr-dot" />
          </>
        )}
      </svg>
      {burst && (
        <div key={burst.id} className="water-burst" aria-hidden>
          <span className="water-ripple" />
          <b>{burst.text}</b>
        </div>
      )}
      <div className="water-ring-text">
        <b>{litres(ml)} L</b>
        <span>/ {litres(goal)} L</span>
        <em>{Math.round(pct * 100)}%</em>
      </div>
    </div>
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
  const [adaptive, setAdaptive] = useState<Adaptive | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.weight(90).then(setHistory).catch(() => undefined);
    api.adaptive().then(setAdaptive).catch(() => undefined);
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
      api.adaptive().then(setAdaptive).catch(() => undefined);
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

      {adaptive && (
        <AdaptiveCard data={adaptive} onChange={(res) => { setAdaptive(res.adaptive); onSaved(res.me); }} onError={onError} />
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

/* ---------- Moslashuvchan TDEE: haqiqiy sarf ---------- */
const kgText = (v: number) => Math.abs(v).toFixed(2).replace(/\.?0+$/, "");
const trend = (kgWeek: number | null) =>
  kgWeek == null || Math.abs(kgWeek) < 0.05 ? "vazningiz deyarli o'zgarmadi"
    : kgWeek < 0 ? `haftasiga ${kgText(kgWeek)} kg ozdingiz` : `haftasiga ${kgText(kgWeek)} kg qo'shdingiz`;

function AdaptiveCard({ data, onChange, onError }: {
  data: Adaptive;
  onChange: (res: { me: Me; adaptive: Adaptive }) => void;
  onError: (msg: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  async function toggle(v: boolean) {
    haptic.tap();
    setBusy(true);
    try {
      onChange(await api.setAdaptive(v));
    } catch (e) {
      onError(errText(e, "Saqlab bo'lmadi"));
    } finally {
      setBusy(false);
    }
  }
  const steps = [
    { label: "Ovqat yozilgan kunlar", have: data.logged_days, need: data.need_logged_days },
    { label: "Vazn o'lchovlari", have: data.weighins, need: data.need_weighins },
    { label: "Kuzatuv muddati, kun", have: data.span_days, need: data.need_span_days },
  ];
  const diff = data.tdee != null && data.formula_tdee != null ? data.tdee - data.formula_tdee : 0;

  return (
    <div className="adaptive-card">
      <div className="setting-row adaptive-head">
        <span className="setting-text">
          <b>Moslashuvchan me'yor</b>
          <small>Haqiqiy natijangizga qarab moslashadi</small>
        </span>
        <Switch on={data.enabled} disabled={busy} onChange={toggle} label="Moslashuvchan me'yor" />
      </div>

      {data.enabled && data.ready && data.tdee != null && (
        <>
          <div className="adaptive-nums">
            <div><small>Haqiqiy sarf</small><b>{n0(data.tdee)}</b><em>kkal/kun</em></div>
            <div><small>Formula</small><b className="muted">{n0(data.formula_tdee ?? 0)}</b><em>kkal/kun</em></div>
            <div><small>Me'yoringiz</small><b className="accent">{n0(data.daily_kcal)}</b><em>kkal/kun</em></div>
          </div>
          <p className="hint adaptive-note">
            Oxirgi {data.span_days} kunda o'rtacha {n0(data.avg_intake ?? 0)} kkal yedingiz va {trend(data.kg_per_week)}.
            {Math.abs(diff) >= 30
              ? ` Demak organizmingiz formuladan ${diff > 0 ? "ko'proq" : "kamroq"} sarflaydi (${diff > 0 ? "+" : ""}${n0(diff)} kkal) — me'yor shunga moslandi.`
              : " Formula sizga to'g'ri kelyapti."}
          </p>
        </>
      )}

      {data.enabled && !data.ready && (
        <>
          <p className="hint adaptive-note">
            Ovqatlarni yozib, haftasiga 1–2 marta tortilib boring. Ma'lumot yetarli bo'lgach, kunlik me'yor
            formuladan emas, sizning haqiqiy natijangizdan hisoblanadi.
          </p>
          {steps.map((s) => (
            <div className="adaptive-step" key={s.label}>
              <span>{s.label}</span>
              <span className="adaptive-bar"><i style={{ width: `${Math.min(100, (s.have / s.need) * 100)}%` }} /></span>
              <b>{Math.min(s.have, s.need)}/{s.need}</b>
            </div>
          ))}
        </>
      )}

      {!data.enabled && (
        <p className="hint adaptive-note">O'chiq: me'yor faqat formula (bo'y, vazn, yosh, faollik) bo'yicha hisoblanadi.</p>
      )}
    </div>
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

/* AI shundan kam ishonsa — foydalanuvchiga "tekshiring" deb ko'rsatiladi */
const LOW_CONFIDENCE = 0.6;
const HINT_EXAMPLES = ["bu manti", "6 ta", "yog'siz", "yarim porsiya", "tovuq go'shti"];

function ConfirmGrams({ state, onConfirm, onCancel, onReanalyze, onLabel }: {
  state: Extract<AnalyzeState, { stage: "confirm" }>;
  onConfirm: (items: MealCreate[]) => Promise<void>;
  onCancel: () => void;
  onReanalyze?: (hint: string) => void;
  onLabel?: (code: string) => void;
}) {
  const [fixOpen, setFixOpen] = useState(false);
  const [hint, setHint] = useState("");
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
        fat_100g: r.item.fat_100g, carbs_100g: r.item.carbs_100g, source: state.barcode ? "barcode" : "ai",
        ai_provider: state.result.provider,
        photo: state.result.photo ?? null,
        // Tasdiqlangan gramm AI taxmini bilan birga — keyingi safar porsiya shu odatga moslashadi
        ...(state.barcode ? {} : { ref: r.item.ref ?? null, ai_grams: r.item.ai_grams ?? null }),
      })));
    } catch {
      setBusy(false);
    }
  }

  return (
    <div className="confirm">
      {state.preview && <img className={`confirm-photo ${state.barcode ? "contain" : ""}`} src={state.preview} alt="" />}
      <h2>Qancha yedingiz?</h2>
      <p className="hint">{state.barcode
        ? state.result.provider === "guess"
          ? "AI mahsulotni tanidi, qiymatlar taxminiy. Aniqroq bo'lishi uchun yorliqni rasmga olish mumkin."
          : state.result.provider === "web"
            ? "AI internetdan topdi — qiymatlarni qadoqdagi bilan solishtirib ko'ring."
            : state.result.provider === "off"
              ? "Qiymatlar qadoqdagi ma'lumotdan (manba: Open Food Facts). Necha gramm (ml) yedingiz?"
              : "Qiymatlar qadoqdagi ma'lumotdan. Necha gramm (ml) yedingiz?"
        : "AI taxminini yozib qo'ydi — kerak bo'lsa grammni to'g'rilang."}</p>
      {rows.map((r, i) => r.removed ? null : (
        <div className="confirm-item" key={i}>
          <div className="confirm-head">
            <b>{r.item.name}</b>
            {r.item.confidence < LOW_CONFIDENCE && <span className="confirm-unsure">Aniq emas</span>}
            {r.item.calibrated && <span className="confirm-calibrated" title="Oldingi tuzatishlaringiz bo'yicha">Odatingizga moslandi</span>}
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
      {onReanalyze && state.preview && !state.barcode && (fixOpen ? (
        <div className="confirm-fix">
          <b>AI nimani noto'g'ri topdi?</b>
          <p className="hint">Taom nomi, dona soni yoki tarkibini yozing — AI rasmni shu izoh bilan qayta ko'radi.</p>
          <textarea rows={2} maxLength={300} value={hint} autoFocus placeholder="Masalan: bu manti, 6 ta"
            onChange={(e) => setHint(e.target.value)} />
          <div className="confirm-portions">
            {HINT_EXAMPLES.map((ex) => (
              <button key={ex} className="chip" onClick={() => {
                haptic.tap();
                setHint((t) => (t.trim() ? `${t.trim().replace(/,$/, "")}, ${ex}` : ex));
              }}>{ex}</button>
            ))}
          </div>
          <button className="btn secondary" disabled={hint.trim().length < 2}
            onClick={() => { haptic.tap(); onReanalyze(hint.trim()); }}>Qayta tahlil qilish</button>
        </div>
      ) : (
        <button className="confirm-fix-link" onClick={() => { haptic.tap(); setFixOpen(true); }}>
          Noto'g'ri aniqlandimi? Izoh yozing
        </button>
      ))}
      {state.barcode && (state.result.provider === "guess" || state.result.provider === "web") && onLabel && (
        <button className="confirm-fix-link" onClick={() => { haptic.tap(); onLabel(state.barcode!); }}>
          Aniqroq: yorliqni rasmga olish
        </button>
      )}
      <button className="btn" disabled={busy || active.length === 0} onClick={save}>
        {busy ? "Saqlanmoqda…" : `Saqlash · +${n0(total)} kkal`}
      </button>
      <button className="btn secondary" disabled={busy} onClick={onCancel}>Bekor qilish</button>
    </div>
  );
}
