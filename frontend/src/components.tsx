import { assetUrl } from "./api";
import { useCallback, useEffect, useId, useState, type ReactNode } from "react";
import { n0, timeHM } from "./format";
import { tg } from "./telegram";
import type { Meal, Totals } from "./types";

/* ---------- Ikonkalar (chiziqli, 24×24) ---------- */
const Svg = ({ children, fill = "none" }: { children: ReactNode; fill?: string }) => (
  <svg viewBox="0 0 24 24" fill={fill} stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
    {children}
  </svg>
);
export const IconCamera = () => (
  <Svg>
    <path d="M4 8h3l2-3h6l2 3h3v11H4z" />
    <circle cx="12" cy="13" r="3.5" />
  </Svg>
);
export const IconImage = () => (
  <Svg>
    <rect x="3.5" y="4.5" width="17" height="15" rx="3" />
    <circle cx="9" cy="10" r="1.8" />
    <path d="M20.5 16l-5-5-8.5 8.5" />
  </Svg>
);
export const IconClose = () => (
  <Svg>
    <path d="M6 6l12 12M18 6L6 18" />
  </Svg>
);
export const IconHome = ({ filled }: { filled?: boolean }) => (
  <Svg fill={filled ? "currentColor" : "none"}>
    <path d="M4 10.5 12 4l8 6.5V19a1 1 0 0 1-1 1h-4.5v-5.5h-5V20H5a1 1 0 0 1-1-1z" />
  </Svg>
);
/** Vilka va pichoq — Ratsion */
export const IconPlan = () => (
  <Svg>
    <path d="M7 3v8M5 3v4a2 2 0 0 0 4 0V3M7 11v10" />
    <path d="M16 3c-1.7 0-3 2.2-3 5s1.3 4 3 4v9" />
  </Svg>
);
export const IconChat = () => (
  <Svg>
    <path d="M5 5h14a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H10l-4.5 3.5V16H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z" />
    <path d="M8.5 10.5h.01M12 10.5h.01M15.5 10.5h.01" strokeWidth="2.4" />
  </Svg>
);
export const IconChart = () => (
  <Svg>
    <path d="M6 20v-7M12 20V5M18 20v-10" />
  </Svg>
);
export const IconUser = ({ filled }: { filled?: boolean }) => (
  <Svg fill={filled ? "currentColor" : "none"}>
    <circle cx="12" cy="8" r="4" />
    <path d="M4.5 20c.8-3.6 3.8-6 7.5-6s6.7 2.4 7.5 6z" />
  </Svg>
);
export const IconCalendar = () => (
  <Svg>
    <rect x="4" y="5.5" width="16" height="14.5" rx="2" />
    <path d="M4 10h16M8.5 3.5v4M15.5 3.5v4" />
  </Svg>
);
export const IconBell = () => (
  <Svg>
    <path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15z" />
    <path d="M10 20.5a2 2 0 0 0 4 0" />
  </Svg>
);
export const IconFlame = () => (
  <Svg>
    <path d="M12 21c-3.6 0-6-2.5-6-5.8 0-3.6 2.6-5.4 3.6-8.7.2-.6 1-.8 1.4-.3C14 9 18 11.3 18 15.2 18 18.5 15.6 21 12 21z" />
    <path d="M12 21c-1.5 0-2.6-1.1-2.6-2.6 0-1.6 1.3-2.5 2.6-4 1.3 1.5 2.6 2.4 2.6 4 0 1.5-1.1 2.6-2.6 2.6z" />
  </Svg>
);
export const IconTarget = () => (
  <Svg>
    <circle cx="12" cy="12" r="8.5" />
    <circle cx="12" cy="12" r="4.5" />
    <path d="M12 12l7-7M16.5 5H19v2.5" />
  </Svg>
);
/** Bilak — oqsil */
export const IconMuscle = () => (
  <Svg>
    <path d="M5 19c-.7-3 .1-6.2 2.2-8.8L9.5 7.5 8 5.5l2-2 3.5 2.5-1 3.5 1 2c2.4-1.5 5.3-.9 6.5 1.4 1 2.1-.2 4.6-2.6 5.4C14 19.4 9 19.6 5 19z" />
  </Svg>
);
export const IconDrop = () => (
  <Svg>
    <path d="M12 3.5c3.2 4 6 7.1 6 10.4A6 6 0 0 1 6 14c0-3.3 2.8-6.4 6-10.5z" />
  </Svg>
);
/** Bug'doy — uglevod */
export const IconWheat = () => (
  <Svg>
    <path d="M12 21V9" />
    <path d="M12 9c-2.2 0-3.5-1.6-3.5-3.8C10.7 5.2 12 6.8 12 9zm0 0c2.2 0 3.5-1.6 3.5-3.8C13.3 5.2 12 6.8 12 9z" />
    <path d="M12 13.5c-2.2 0-3.5-1.6-3.5-3.8 2.2 0 3.5 1.6 3.5 3.8zm0 0c2.2 0 3.5-1.6 3.5-3.8-2.2 0-3.5 1.6-3.5 3.8z" />
    <path d="M12 18c-2.2 0-3.5-1.6-3.5-3.8 2.2 0 3.5 1.6 3.5 3.8zm0 0c2.2 0 3.5-1.6 3.5-3.8-2.2 0-3.5 1.6-3.5 3.8z" />
  </Svg>
);
export const IconPlusCircle = () => (
  <Svg>
    <circle cx="12" cy="12" r="8.5" />
    <path d="M12 8v8M8 12h8" />
  </Svg>
);
/** Kosa — Ratsion plitkasi */
export const IconBowl = () => (
  <Svg>
    <path d="M3.5 11.5h17a8.5 8.5 0 0 1-17 0z" />
    <path d="M9 7.5c0-1 1-1.3 1-2.3M12.5 7.5c0-1 1-1.3 1-2.3M7 11.5c.5-1.6 2-2.5 3.5-2.5M17 11.5c-.6-1.8-2.3-3-4.3-3" />
  </Svg>
);
/** Tarozi — Vazn */
export const IconScale = () => (
  <Svg>
    <rect x="4" y="4" width="16" height="16" rx="3" />
    <path d="M8.5 9.5a5 5 0 0 1 7 0L13 12" />
    <path d="M9 16h6" />
  </Svg>
);
export const IconHeart = ({ filled }: { filled?: boolean }) => (
  <Svg fill={filled ? "currentColor" : "none"}>
    <path d="M12 20s-7.5-4.6-7.5-10.2A4.3 4.3 0 0 1 12 7.2a4.3 4.3 0 0 1 7.5 2.6C19.5 15.4 12 20 12 20z" />
  </Svg>
);
/** Oshpaz qalpog'i — Retseptlar */
export const IconChefHat = () => (
  <Svg>
    <path d="M7 17.5V13a4 4 0 0 1 1.4-7.7A4.5 4.5 0 0 1 16 5.4 4 4 0 0 1 17 13v4.5z" />
    <path d="M7 20.5h10M7 17.5v3M17 17.5v3" />
  </Svg>
);
export const IconClock = () => (
  <Svg>
    <circle cx="12" cy="12" r="8.5" />
    <path d="M12 7.5V12l3 2" />
  </Svg>
);
export const IconGear = () => (
  <Svg>
    <circle cx="12" cy="12" r="3" />
    <path d="M12 2.8l1.6 2.3 2.7-.6.7 2.7 2.6 1-.8 2.6 1.8 2.1-2.2 1.6.2 2.8-2.8.4-1.2 2.5-2.6-1.1L9.4 20.3l-1.2-2.5-2.8-.4.2-2.8-2.2-1.6L5.2 11l-.8-2.6 2.6-1 .7-2.7 2.7.6z" />
  </Svg>
);
export const IconPencil = () => (
  <Svg>
    <path d="M4.5 19.5l1-4.2L15.8 5a2 2 0 0 1 2.9 0l.3.3a2 2 0 0 1 0 2.9L8.7 18.5z" />
    <path d="M13.5 7.3l3.2 3.2" />
  </Svg>
);
export const IconSparkle = () => (
  <Svg>
    <path d="M10 3.5l1.6 4.4 4.4 1.6-4.4 1.6L10 15.5l-1.6-4.4L4 9.5l4.4-1.6z" />
    <path d="M17.5 14l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z" />
  </Svg>
);
export const IconDumbbell = () => (
  <Svg>
    <path d="M7 7v10M4.5 9v6M17 7v10M19.5 9v6M7 12h10M2.5 12h2M19.5 12h2" />
  </Svg>
);
export const IconApple = () => (
  <Svg>
    <path d="M12 8c-1.6-1-5.5-1.2-6.5 2.5-.9 3.5 1.2 9.5 4 9.5 1 0 1.5-.5 2.5-.5s1.5.5 2.5.5c2.8 0 4.9-6 4-9.5C17.5 6.8 13.6 7 12 8z" />
    <path d="M12 8c0-2 .8-3.6 2.5-4.5" />
  </Svg>
);
export const IconGlass = () => (
  <Svg>
    <path d="M5.5 4h13l-1.6 15a2 2 0 0 1-2 1.8H9.1a2 2 0 0 1-2-1.8z" />
    <path d="M6.4 9.5h11.2" />
  </Svg>
);
export const IconBottle = () => (
  <Svg>
    <path d="M9.5 2.8h5M10 2.8v3.1L8 8.4A3 3 0 0 0 7.3 10.3V19a2 2 0 0 0 2 2h5.4a2 2 0 0 0 2-2v-8.7a3 3 0 0 0-.7-1.9l-2-2.5V2.8" />
    <path d="M7.3 12.5h9.4" />
  </Svg>
);
export const IconSliders = () => (
  <Svg>
    <path d="M4 8h3.2M12.8 8H20M4 16h9.2M18.8 16H20" />
    <circle cx="10" cy="8" r="2.6" />
    <circle cx="16" cy="16" r="2.6" />
  </Svg>
);
export const IconBarcode = () => (
  <Svg>
    <path d="M4 7V5.5A1.5 1.5 0 0 1 5.5 4H7M17 4h1.5A1.5 1.5 0 0 1 20 5.5V7M20 17v1.5a1.5 1.5 0 0 1-1.5 1.5H17M7 20H5.5A1.5 1.5 0 0 1 4 18.5V17" />
    <path d="M7.5 8v8M10 8v8M12.5 8v8M15 8v8M16.8 8v8" />
  </Svg>
);
export const IconFlip = () => (
  <Svg>
    <path d="M19.5 9.5A7.5 7.5 0 0 0 6 6.5L4.5 8" />
    <path d="M4.5 4v4h4" />
    <path d="M4.5 14.5A7.5 7.5 0 0 0 18 17.5l1.5-1.5" />
    <path d="M19.5 20v-4h-4" />
    <circle cx="12" cy="12" r="2.2" />
  </Svg>
);
export const IconBolt = () => (
  <Svg>
    <path d="M13 3 5.5 13.5H12L11 21l7.5-10.5H12z" />
  </Svg>
);
export const IconRuler = () => (
  <Svg>
    <path d="M8 3h8v18H8z" />
    <path d="M8 7h3M8 11h4M8 15h3M8 19h4" />
  </Svg>
);
export const IconArrowRight = () => (
  <Svg>
    <path d="M5 12h14M13 6l6 6-6 6" />
  </Svg>
);
export const IconSearch = () => (
  <Svg>
    <circle cx="11" cy="11" r="6.5" />
    <path d="M16 16l4 4" />
  </Svg>
);
export const IconUndo = () => (
  <Svg>
    <path d="M9 7 4.5 11.5 9 16" />
    <path d="M4.5 11.5H15a4.5 4.5 0 0 1 0 9h-2" />
  </Svg>
);
export const IconCheck = () => (
  <Svg>
    <path d="M5 12.5l4.5 4.5L19 7.5" />
  </Svg>
);
const CHEVRON = { left: "M15 6l-6 6 6 6", right: "M9 6l6 6-6 6", down: "M6 9l6 6 6-6" } as const;
export const IconChevron = ({ dir }: { dir: keyof typeof CHEVRON }) => (
  <Svg>
    <path d={CHEVRON[dir]} />
  </Svg>
);

/* ---------- Kaloriya halqasi (to'q sariq gradient) ---------- */
export function Ring({ value, goal }: { value: number; goal: number }) {
  const id = useId().replace(/:/g, "");
  const r = 74;
  const c = 2 * Math.PI * r;
  const ratio = goal > 0 ? value / goal : 0;
  const over = ratio > 1;
  // Bo'sh kunda yoy ko'rinmaydi (yumaloq uchi nuqta qoldirmasin)
  const shown = value > 0 ? Math.min(ratio, 1) : 0;
  return (
    <div className={`ring ${over ? "over" : ""}`}>
      <svg viewBox="0 0 172 172">
        <defs>
          <linearGradient id={`rg${id}`} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#ffb057" />
            <stop offset="1" stopColor="#ff6a00" />
          </linearGradient>
        </defs>
        <circle cx="86" cy="86" r={r} stroke="var(--ring-track)" strokeWidth="12" fill="none" />
        <circle
          className="ring-progress"
          cx="86" cy="86" r={r} fill="none" strokeWidth="12" strokeLinecap="round"
          stroke={over ? "var(--danger)" : `url(#rg${id})`}
          strokeDasharray={c} strokeDashoffset={c * (1 - shown)} opacity={shown > 0 ? 1 : 0}
        />
      </svg>
      <div className="ring-center">
        <span className="ring-flame"><IconFlame /></span>
        <b>{n0(Math.abs(goal - value))}</b>
        <span>{over ? "kkal ortiqcha" : "kkal qoldi"}</span>
      </div>
    </div>
  );
}

/* ---------- Oqsil / yog' / uglevod ---------- */
const MACRO_DEFAULT_GOALS = { protein: 120, fat: 70, carbs: 250 };
const MACRO_ITEMS = [
  { key: "protein", label: "Oqsil", color: "var(--protein)", icon: <IconMuscle /> },
  { key: "fat", label: "Yog'", color: "var(--fat)", icon: <IconDrop /> },
  { key: "carbs", label: "Uglevod", color: "var(--carbs)", icon: <IconWheat /> },
] as const;

export function Macros({ totals, goals }: { totals: Totals; goals?: Partial<Record<"protein" | "fat" | "carbs", number | null>> }) {
  return (
    <div className="card macros">
      {MACRO_ITEMS.map(({ key, label, color, icon }) => {
        const goal = goals?.[key] || MACRO_DEFAULT_GOALS[key];
        return (
          <div className="macro" key={key} style={{ "--c": color } as React.CSSProperties}>
            <div className="macro-head"><span className="macro-icon">{icon}</span>{label}</div>
            <div className="macro-val"><b>{n0(totals[key])}</b> / {n0(goal)} g</div>
            <div className="bar">
              <i style={{ width: `${Math.min(100, (totals[key] / goal) * 100)}%` }} />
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

// Rasmsiz ovqat (yozib qo'shilgan, ratsiondan) — belgi bilan ko'rsatiladi
const SOURCE_EMOJI: Record<string, string> = { ai: "🍽", plan: "🥗", manual: "✏️" };

/* ---------- Rangli nuqtali makrolar: oqsil · yog' · uglevod ---------- */
export function MacroDots({ protein, fat, carbs }: { protein: number; fat: number; carbs: number }) {
  return (
    <span className="mdots">
      <span className="mdot"><i style={{ background: "var(--protein)" }} />{n0(protein)} g</span>
      <span className="mdot"><i style={{ background: "var(--fat)" }} />{n0(fat)} g</span>
      <span className="mdot"><i style={{ background: "var(--carbs)" }} />{n0(carbs)} g</span>
    </span>
  );
}

/* ---------- Bitta ovqat kartochkasi ---------- */
export function MealRow({ meal, timeZone, onClick }: { meal: Meal; timeZone?: string; onClick?: () => void }) {
  return (
    <button className="meal" onClick={onClick} disabled={!onClick}>
      <Photo src={meal.photo_url} emoji={SOURCE_EMOJI[meal.source] ?? "🍽"} className="meal-photo" />
      <span className="meal-main">
        <span className="meal-name">{meal.name}</span>
        <span className="meal-sub">
          {timeZone ? `${timeHM(meal.eaten_at, timeZone)} · ` : ""}{n0(meal.grams)} g
        </span>
        <MacroDots protein={meal.protein} fat={meal.fat} carbs={meal.carbs} />
      </span>
      <span className="meal-kcal">
        {n0(meal.kcal)}<small>kkal</small>
      </span>
    </button>
  );
}

/* ---------- Sarlavha ostidagi sana ---------- */
export function DateLine({ children, pill }: { children: ReactNode; pill?: boolean }) {
  return <span className={pill ? "date-pill" : "date-line"}><IconCalendar />{children}</span>;
}

/* ---------- Yoqish/o'chirish tugmasi ---------- */
export function Switch({ on, onChange, disabled, label }: { on: boolean; onChange: (v: boolean) => void; disabled?: boolean; label: string }) {
  return (
    <button
      role="switch" aria-checked={on} aria-label={label} disabled={disabled}
      className={`switch ${on ? "on" : ""}`} onClick={() => onChange(!on)}
    >
      <i />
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
export function Sheet({ onClose, children, className = "" }: { onClose: () => void; children: ReactNode; className?: string }) {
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
      <div className={`sheet ${className}`} role="dialog" aria-modal="true">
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
  return msg ? <div className={`toast ${msg.error ? "error" : ""}`} role="status">{msg.text}</div> : null;
}

export function useToast() {
  const [msg, setMsg] = useState<ToastMsg>(null);
  const clear = useCallback(() => setMsg(null), []);
  return { msg, show: setMsg, clear };
}
