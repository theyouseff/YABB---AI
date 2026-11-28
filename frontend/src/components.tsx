import { assetUrl } from "./api";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { n0, timeHM } from "./format";
import { tg } from "./telegram";
import type { Meal, Totals } from "./types";

/* ---------- Ikonkalar ---------- */
const Svg = ({ children }: { children: ReactNode }) => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
    {children}
  </svg>
);
export const IconCamera = () => (
  <Svg>
    <path d="M4 8h3l2-3h6l2 3h3v11H4z" />
    <circle cx="12" cy="13" r="3.5" />
  </Svg>
);
export const IconToday = () => (
  <Svg>
    <circle cx="12" cy="12" r="8.5" />
    <path d="M12 7.5V12l3 2" />
  </Svg>
);
export const IconPlan = () => (
  <Svg>
    <path d="M7 3v8M5 3v4a2 2 0 0 0 4 0V3M7 11v10" />
    <path d="M16 3c-1.7 0-3 2.2-3 5s1.3 4 3 4v9" />
  </Svg>
);
export const IconChat = () => (
  <Svg>
    <path d="M4 5h16v11H9l-5 4z" />
    <path d="M8 10h8M8 13h5" />
  </Svg>
);
export const IconChart = () => (
  <Svg>
    <path d="M5 20V11M12 20V5M19 20v-7" />
  </Svg>
);
export const IconSettings = () => (
  <Svg>
    <path d="M4 7h10M18 7h2M4 17h4M12 17h8" />
    <circle cx="16" cy="7" r="2" />
    <circle cx="10" cy="17" r="2" />
  </Svg>
);
const CHEVRON = { left: "M15 6l-6 6 6 6", right: "M9 6l6 6-6 6", down: "M6 9l6 6 6-6" } as const;
export const IconChevron = ({ dir }: { dir: keyof typeof CHEVRON }) => (
  <Svg>
    <path d={CHEVRON[dir]} />
  </Svg>
);

/* ---------- Kaloriya halqasi ---------- */
export function Ring({ value, goal }: { value: number; goal: number }) {
  const r = 69;
  const c = 2 * Math.PI * r;
  const ratio = goal > 0 ? value / goal : 0;
  const over = ratio > 1;
  return (
    <div className="ring">
      <svg viewBox="0 0 148 148">
        <circle cx="74" cy="74" r={r} stroke="var(--fill)" strokeWidth="10" fill="none" />
        <circle
          cx="74" cy="74" r={r} fill="none" strokeWidth="10" strokeLinecap="round"
          stroke={over ? "var(--danger)" : "var(--accent)"}
          strokeDasharray={c} strokeDashoffset={c * (1 - Math.min(ratio, 1))}
          style={{ transition: "stroke-dashoffset .6s ease" }}
        />
      </svg>
      <div className="ring-center">
        <b className={over ? "over" : ""}>{n0(Math.abs(goal - value))}</b>
        <span>{over ? "kkal ortiqcha" : "kkal qoldi"}</span>
      </div>
    </div>
  );
}

/* ---------- Oqsil / yog' / uglevod ---------- */
const MACRO_DEFAULT_GOALS = { protein: 120, fat: 70, carbs: 250 };

export function Macros({ totals, goals }: { totals: Totals; goals?: Partial<Record<"protein" | "fat" | "carbs", number | null>> }) {
  const items = [
    { key: "protein", label: "Oqsil", color: "var(--protein)" },
    { key: "fat", label: "Yog'", color: "var(--fat)" },
    { key: "carbs", label: "Uglevod", color: "var(--carbs)" },
  ] as const;
  return (
    <div className="macros">
      {items.map(({ key, label, color }) => {
        const goal = goals?.[key] || MACRO_DEFAULT_GOALS[key];
        return (
          <div className="macro" key={key}>
            <small>{label}</small>
            <b>{n0(totals[key])}</b> <span className="hint">/ {goal} g</span>
            <div className="bar">
              <i style={{ width: `${Math.min(100, (totals[key] / goal) * 100)}%`, background: color }} />
            </div>
          </div>
        );
      })}
    </div>
  );
}

/* ---------- Rasm (yuklanmasa — chiroyli zaxira fon) ---------- */
export function Photo({ src, emoji = "🍽", className = "" }: { src?: string | null; emoji?: string; className?: string }) {
  const [failed, setFailed] = useState(false);
  useEffect(() => setFailed(false), [src]);
  if (!src || failed) {
    return <div className={`photo photo-empty ${className}`}><span>{emoji}</span></div>;
  }
  return <img className={`photo ${className}`} src={assetUrl(src) ?? undefined} alt="" loading="lazy" onError={() => setFailed(true)} />;
}

const SOURCE_EMOJI: Record<string, string> = { ai: "📷", plan: "🥗", manual: "✏️" };

/* ---------- Rangli nuqtali makrolar: oqsil · yog' · uglevod ---------- */
export function MacroDots({ protein, fat, carbs }: { protein: number; fat: number; carbs: number }) {
  return (
    <div className="mdots">
      <span className="mdot"><i style={{ background: "var(--protein)" }} />{n0(protein)}</span>
      <span className="mdot"><i style={{ background: "var(--fat)" }} />{n0(fat)}</span>
      <span className="mdot"><i style={{ background: "var(--carbs)" }} />{n0(carbs)}</span>
    </div>
  );
}

/* ---------- Bitta ovqat kartochkasi ---------- */
export function MealRow({ meal, timeZone, onClick }: { meal: Meal; timeZone?: string; onClick?: () => void }) {
  return (
    <button className="meal" onClick={onClick} disabled={!onClick}>
      <Photo src={meal.photo_url} emoji={SOURCE_EMOJI[meal.source] ?? "🍽"} className="meal-photo" />
      <span className="meal-main">
        <div className="meal-name">{meal.name}</div>
        <div className="meal-sub">
          {timeZone ? `${timeHM(meal.eaten_at, timeZone)} · ` : ""}{n0(meal.grams)} g
        </div>
        <MacroDots protein={meal.protein} fat={meal.fat} carbs={meal.carbs} />
      </span>
      <span className="meal-kcal">
        {n0(meal.kcal)}<small>kkal</small>
      </span>
    </button>
  );
}

/* ---------- Ro'yxat ko'rinishidagi skelet ---------- */
export function SkeletonRows({ count = 3 }: { count?: number }) {
  return (
    <>
      {Array.from({ length: count }, (_, i) => (
        <div className="sk-row" key={i}>
          <div className="skeleton sk-photo" />
          <div className="sk-lines">
            <div className="skeleton sk-line" style={{ width: "60%" }} />
            <div className="skeleton sk-line" style={{ width: "40%" }} />
          </div>
        </div>
      ))}
    </>
  );
}

/* ---------- Pastdan chiqadigan oyna ---------- */
export function Sheet({ onClose, children }: { onClose: () => void; children: ReactNode }) {
  // Telegram'ning tizim "Orqaga" tugmasi oynani yopadi
  useEffect(() => {
    const bb = tg?.BackButton;
    if (!bb) return;
    bb.show();
    bb.onClick(onClose);
    return () => {
      bb.offClick(onClose);
      bb.hide();
    };
  }, [onClose]);
  return (
    <>
      <div className="backdrop" onClick={onClose} />
      <div className="sheet" role="dialog">
        <div className="sheet-grip" />
        {children}
      </div>
    </>
  );
}

/* ---------- Qisqa xabar ---------- */
export type ToastMsg = { text: string; error?: boolean } | null;

export function Toast({ msg, onDone }: { msg: ToastMsg; onDone: () => void }) {
  useEffect(() => {
    if (!msg) return;
    const t = setTimeout(onDone, msg.error ? 4000 : 2200);
    return () => clearTimeout(t);
  }, [msg, onDone]);
  return msg ? <div className={`toast ${msg.error ? "error" : ""}`}>{msg.text}</div> : null;
}

export function useToast() {
  const [msg, setMsg] = useState<ToastMsg>(null);
  const clear = useCallback(() => setMsg(null), []);
  return { msg, show: setMsg, clear };
}
