import { useCallback, useEffect, useState } from "react";
import { api, ApiError, assetUrl } from "./api";
import { dayTitle, n0 } from "./format";
import { IconChevron, MacroDots, Photo } from "./components";
import { confirmDialog, haptic } from "./telegram";
import type { DayPlan, PlanMeal } from "./types";

const EMOJI = { breakfast: "🌅", lunch: "🍲", dinner: "🌙", snack: "🍎" } as const;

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
  | { kind: "loading"; regenerating?: boolean }
  | { kind: "ready"; plan: DayPlan }
  | { kind: "error"; message: string };

export function PlanPage({ onEaten, onError }: { onEaten: (kcal: number) => void; onError: (msg: string) => void }) {
  const [state, setState] = useState<State>(() => {
    const plan = freshCache();
    return plan ? { kind: "ready", plan } : { kind: "loading" };
  });
  const [busyMeal, setBusyMeal] = useState<number | null>(null);

  const show = useCallback((plan: DayPlan) => { remember(plan); setState({ kind: "ready", plan }); }, []);

  const load = useCallback(() => {
    // Keshdagi ratsion darhol ko'rinadi, yangisi jimgina tekshiriladi
    if (!freshCache()) setState({ kind: "loading" });
    prefetchPlan()
      .then(show)
      .catch((e) => {
        if (!freshCache()) setState({ kind: "error", message: e instanceof ApiError ? e.message : "Yuklab bo'lmadi" });
      });
  }, [show]);

  useEffect(load, [load]);

  // Rasmlar fonda qidirilayotgan bo'lsa — har 15 soniyada jimgina yangilaymiz
  const pendingImages = state.kind === "ready" && state.plan.meals.some((m) => m.image_pending);
  useEffect(() => {
    if (!pendingImages) return;
    let tries = 0;
    const id = setInterval(() => {
      if (++tries > 20) return clearInterval(id);
      api.plan().then((plan) => setState((s) => { if (s.kind !== "ready") return s; remember(plan); return { kind: "ready", plan }; }))
        .catch(() => undefined);
    }, 15000);
    return () => clearInterval(id);
  }, [pendingImages]);

  async function regenerate() {
    if (state.kind !== "ready") return;
    if (!(await confirmDialog("Boshqa ratsion tuzilsinmi? \"Yedim\" belgilari ham yangilanadi."))) return;
    haptic.tap();
    const prev = state.plan;
    setState({ kind: "loading", regenerating: true });
    try {
      show(await api.regeneratePlan());
      haptic.success();
    } catch (e) {
      haptic.error();
      onError(e instanceof ApiError ? e.message : "Xatolik yuz berdi");
      setState({ kind: "ready", plan: prev });
    }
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
      onError(e instanceof ApiError ? e.message : "Qo'shib bo'lmadi");
    } finally {
      setBusyMeal(null);
    }
  }

  if (state.kind === "loading") {
    return (
      <>
        <div className="header"><h1>Ratsion</h1></div>
        <div className="card empty">
          <div className="empty-title pulse">
            {state.regenerating ? "Yangi variant tuzilmoqda…" : "Sizga mos ratsion tuzilmoqda…"}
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
    );
  }

  if (state.kind === "error") {
    return (
      <>
        <div className="header"><h1>Ratsion</h1></div>
        <div className="card empty">
          <p>{state.message}</p>
          <button className="btn" onClick={load}>Qayta urinish</button>
        </div>
      </>
    );
  }

  const { plan } = state;
  const eaten = plan.meals.filter((m) => m.eaten);
  const eatenKcal = eaten.reduce((s, m) => s + m.kcal, 0);

  return (
    <>
      <div className="header">
        <h1>Ratsion</h1>
        <span className="hint">{dayTitle(plan.date)}</span>
      </div>

      <div className="card">
        <div className="plan-summary-top">
          <div className="figure lg"><small>Bugungi reja</small><b>{n0(plan.total_kcal)}<span> kkal</span></b></div>
          <div className="figure"><small>Yedingiz</small><b>{eaten.length} / {plan.meals.length}</b></div>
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

      {plan.meals.map((m) => (
        <PlanMealCard key={m.index} meal={m} busy={busyMeal} onEat={() => eat(m.index)} />
      ))}

      {plan.tips.length > 0 && (
        <>
          <div className="section-title">Tezroq natija uchun</div>
          <div className="card">
            <ul className="plan-tips">
              {plan.tips.map((t, i) => <li key={i}>{t}</li>)}
            </ul>
          </div>
        </>
      )}

      {plan.variants_left > 0 ? (
        <button className="text-btn plan-regen" onClick={regenerate}>
          Boshqa variant · {plan.variants_left} ta qoldi
        </button>
      ) : (
        <p className="hint plan-end">Ertaga yangi ratsion tuziladi</p>
      )}
    </>
  );
}

function PlanMealCard({ meal: m, busy, onEat }: { meal: PlanMeal; busy: number | null; onEat: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <div className={`card plan-meal ${m.eaten ? "eaten" : ""}`}>
      <div className="plan-photo-wrap">
        <Photo src={m.image_url} emoji={EMOJI[m.type]} className="plan-photo" />
        <span className="plan-chip">{m.label}{m.time ? ` · ${m.time}` : ""}</span>
        {m.eaten && <span className="plan-chip plan-chip-done">✓ Yedingiz</span>}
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
              <span>{it.name}</span>
              <span className="hint">{n0(it.grams)} g · {n0(it.kcal)} kkal</span>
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
          <button className="btn tinted" disabled={busy !== null} onClick={onEat}>
            {busy === m.index ? "Qo'shilmoqda…" : `Yedim · +${n0(m.kcal)} kkal`}
          </button>
        )}
      </div>
    </div>
  );
}
