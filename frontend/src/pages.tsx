import { useCallback, useEffect, useState, type ReactNode } from "react";
import { api, ApiError } from "./api";
import {
  DateLine, IconBell, IconBolt, IconBowl, IconCalendar, IconCamera, IconChart, IconChevron, IconDrop, IconFlame, IconGear,
  IconPencil, IconPlan, IconPlusCircle, IconRuler, IconScale, IconTarget, Macros, MealRow, Ring, Sheet, SkeletonRows,
} from "./components";
import { dayTitle, n0, parseDay, weekdayShort } from "./format";
import { waterLabel } from "./sheets";
import { haptic } from "./telegram";
import type { Day, Me, Meal, Water, Week } from "./types";

/* ---------- Bugun ---------- */
export function TodayPage({ me, day, water, onEdit, onAddMeal, onOpenPlan, onWater, onWeight, onBell }: {
  me: Me;
  day: Day | null;
  water: Water | null;
  onEdit: (m: Meal) => void;
  onAddMeal: () => void;
  onOpenPlan: () => void;
  onWater: () => void;
  onWeight: () => void;
  onBell: () => void;
}) {
  if (!day) return <Skeleton />;
  const waterGoal = water?.goal_ml || me.water_goal_ml || 2000;
  return (
    <>
      <div className="today-hero">
        {/* Fondagi sportchi: ayol foydalanuvchiga — ayol, erkakka — erkak */}
        <img className="hero-athlete" src={me.sex === "female" ? "/hero-athlete-female.jpg" : "/hero-athlete-v2.jpg"}
          alt="" aria-hidden decoding="async" />
        <div className="header">
          <div className="header-titles">
            <h1>Bugun</h1>
            <DateLine>{dayTitle(day.date)}</DateLine>
          </div>
          <button className="icon-btn" onClick={() => { haptic.tap(); onBell(); }} aria-label="Bildirishnomalar">
            <IconBell />
          </button>
        </div>

        <div className="ring-card">
          <Ring value={day.totals.kcal} goal={day.goal_kcal} />
          <div className="ring-side">
            <div className="figure">
              <span className="figure-icon"><IconPlan /></span>
              <span><small>Yedingiz</small><b>{n0(day.totals.kcal)} <span>kkal</span></b></span>
            </div>
            <div className="figure">
              <span className="figure-icon"><IconTarget /></span>
              <span><small>Maqsad</small><b>{n0(day.goal_kcal)} <span>kkal</span></b></span>
            </div>
          </div>
        </div>
      </div>

      <Macros totals={day.totals} goals={{ protein: me.protein_goal, fat: me.fat_goal, carbs: me.carbs_goal }} />

      <div className="quick">
        <button className="quick-tile primary" onClick={onAddMeal}>
          <IconPlusCircle /><span>Ovqat qo'shish</span>
        </button>
        <button className="quick-tile" onClick={() => { haptic.tap(); onOpenPlan(); }}>
          <IconBowl /><span>Ratsion</span>
        </button>
        <button className="quick-tile" onClick={() => { haptic.tap(); onWater(); }}>
          <IconDrop /><span>Suv</span>
          <small>{waterLabel({ date: day.date, ml: water?.ml ?? 0, goal_ml: waterGoal })}</small>
        </button>
        <button className="quick-tile" onClick={() => { haptic.tap(); onWeight(); }}>
          <IconScale /><span>Vazn</span>
          {me.weight_kg != null && <small>{me.weight_kg} kg</small>}
        </button>
      </div>

      <div className="section-title">
        Bugungi ovqatlar
        <span className="hint">{day.meals.length} ta</span>
      </div>
      <div className="card list-card">
        {day.meals.length === 0 ? (
          <div className="empty">
            <div className="icon-circle"><IconCamera /></div>
            <div className="empty-title">Hali ovqat yo'q</div>
            <p>Ovqatni rasmga oling — qolganini AI qiladi.</p>
          </div>
        ) : (
          [...day.meals].reverse().map((m) => (
            <MealRow key={m.id} meal={m} timeZone={me.timezone} onClick={() => onEdit(m)} />
          ))
        )}
      </div>
    </>
  );
}

/* ---------- Tarix ---------- */
// Grafik o'lchamlari (styles.css dagi .chart bilan mos): ustunlar maydoni va pastdagi kun nomi joyi
const PLOT_H = 120;
const LABEL_H = 22;

export function HistoryPage({ me, refreshKey }: { me: Me; refreshKey: number }) {
  const [days, setDays] = useState<7 | 30>(7);
  const [week, setWeek] = useState<Week | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [day, setDay] = useState<Day | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setError(null);
    api.week(days).then((w) => {
      setWeek(w);
      setSelected((s) => (s && w.days.some((d) => d.date === s) ? s : w.days[w.days.length - 1].date));
    }).catch((e) => setError(e instanceof ApiError ? e.message : "Yuklab bo'lmadi"));
  }, [refreshKey, days]);

  useEffect(() => {
    if (!selected) return;
    setDay(null);
    api.day(selected).then(setDay).catch(() => setDay(null));
  }, [selected, refreshKey]);

  const header = (
    <div className="header">
      <h1>Tarix</h1>
      <label className="select-pill">
        <select
          value={days} aria-label="Davr"
          onChange={(e) => { haptic.tap(); setWeek(null); setDays(Number(e.target.value) as 7 | 30); }}
        >
          <option value={7}>Oxirgi 7 kun</option>
          <option value={30}>Oxirgi 30 kun</option>
        </select>
        <IconChevron dir="down" />
      </label>
    </div>
  );

  if (error) return <>{header}<div className="card empty"><p>{error}</p></div></>;
  if (!week) {
    return (
      <>
        {header}
        <div className="skeleton" style={{ height: 96, marginBottom: 12 }} />
        <div className="skeleton" style={{ height: 196, marginBottom: 12 }} />
        <div className="card"><SkeletonRows count={2} /></div>
      </>
    );
  }

  const today = week.days[week.days.length - 1].date;
  const max = Math.max(week.goal_kcal * 1.15, ...week.days.map((d) => d.totals.kcal));
  const logged = week.days.filter((d) => d.meals_count > 0);
  const onTarget = logged.filter((d) => d.totals.kcal <= week.goal_kcal).length;
  const dense = week.days.length > 10;

  return (
    <>
      {header}

      <div className="card stats3">
        <div className="stat"><span className="stat-icon"><IconChart /></span><small>O'rtacha</small><b>{n0(week.average_kcal)}</b></div>
        <div className="stat"><span className="stat-icon"><IconTarget /></span><small>Maqsad</small><b>{n0(week.goal_kcal)}</b></div>
        <div className="stat"><span className="stat-icon"><IconCalendar /></span><small>Me'yorda</small><b>{onTarget}/{logged.length || 0}<span> kun</span></b></div>
      </div>

      <div className="card">
        <div className={`chart ${dense ? "dense" : ""}`}>
          <div className="goal-line" style={{ bottom: LABEL_H + (week.goal_kcal / max) * PLOT_H }}>
            <span>{n0(week.goal_kcal)}</span>
          </div>
          {week.days.map((d, i) => {
            const h = d.totals.kcal === 0 ? 3 : Math.max(4, (d.totals.kcal / max) * PLOT_H);
            const cls = d.totals.kcal === 0 ? "zero" : d.totals.kcal > week.goal_kcal ? "over" : "";
            // 30 kunda har 5-kun va bugun belgilanadi
            const label = !dense ? weekdayShort(d.date)
              : d.date === today || (week.days.length - 1 - i) % 5 === 0 ? String(parseDay(d.date).getDate()) : "";
            return (
              <button
                key={d.date}
                className={`chart-col ${d.date === selected ? "selected" : ""} ${d.date === today ? "today" : ""}`}
                onClick={() => { haptic.tap(); setSelected(d.date); }}
                aria-label={`${d.date}: ${n0(d.totals.kcal)} kkal`}
              >
                <div className={`chart-bar ${cls}`} style={{ height: h }} />
                <small>{label}</small>
              </button>
            );
          })}
        </div>
      </div>

      {selected && (
        <>
          <div className="section-title">
            {dayTitle(selected, today)}
            <span className="hint">{day ? `${n0(day.totals.kcal)} kkal` : "…"}</span>
          </div>
          <div className="card list-card">
            {!day ? <SkeletonRows /> : day.meals.length === 0 ? (
              <div className="empty"><p>Bu kunda yozuv yo'q</p></div>
            ) : (
              [...day.meals].reverse().map((m) => <MealRow key={m.id} meal={m} timeZone={me.timezone} />)
            )}
          </div>
        </>
      )}
    </>
  );
}

/* ---------- Profil ---------- */
const GOAL_LABEL = { lose: "Ozish", maintain: "Vaznni saqlash", gain: "Semirish" } as const;
const ACTIVITY_LABEL = { low: "Kam", medium: "O'rtacha", high: "Ko'p" } as const;

export function ProfilePage({ me, onSaved, onError, onEditProfile }: {
  me: Me; onSaved: (m: Me) => void; onError: (msg: string) => void; onEditProfile: () => void;
}) {
  const [settings, setSettings] = useState(false);
  const openSettings = () => { haptic.tap(); setSettings(true); };
  const closeSettings = useCallback(() => setSettings(false), []);

  return (
    <>
      <div className="header">
        <h1>Profil</h1>
        <button className="icon-btn" onClick={openSettings} aria-label="Sozlamalar"><IconGear /></button>
      </div>

      <div className="card group">
        <button className="group-row profile-head" onClick={() => { haptic.tap(); onEditProfile(); }} aria-label="Profilni tahrirlash">
          <span className="avatar">{(me.first_name || "?").trim().charAt(0).toUpperCase()}</span>
          <span className="profile-name">{me.first_name} {me.last_name || ""}</span>
          <IconChevron dir="right" />
        </button>
        <InfoRow icon={<IconCalendar />} label="Yosh · jins" value={`${me.age ?? "—"} · ${me.sex === "female" ? "Ayol" : "Erkak"}`} />
        <InfoRow icon={<IconRuler />} label="Bo'y" value={me.height_cm ? `${me.height_cm} sm` : "—"} />
        <InfoRow icon={<IconScale />} label="Vazn" value={me.weight_kg ? `${me.weight_kg} kg` : "—"} />
        <InfoRow icon={<IconTarget />} label="Maqsad"
          value={`${me.goal ? GOAL_LABEL[me.goal] : "—"}${me.goal === "gain" ? (me.gain_type === "mass" ? " · vazn" : " · mushak") : ""}${me.goal !== "maintain" && me.target_weight_kg ? ` → ${me.target_weight_kg} kg` : ""}`} />
        <InfoRow icon={<IconBolt />} label="Faollik" value={me.activity ? ACTIVITY_LABEL[me.activity] : "—"} />
      </div>
      <p className="group-foot">Vazn o'zgarganda yangilang — kunlik me'yor qayta hisoblanadi</p>

      <div className="section-title">Kunlik kaloriya</div>
      <div className="kcal-card">
        <span className="kcal-flame"><IconFlame /></span>
        <b>{n0(me.daily_kcal_goal)}</b><span className="kcal-unit">kkal</span>
        <button className="icon-btn ghost" onClick={openSettings} aria-label="Kunlik kaloriyani o'zgartirish"><IconPencil /></button>
      </div>

      {settings && (
        <SettingsSheet
          me={me}
          onClose={closeSettings}
          onSaved={(m) => { setSettings(false); onSaved(m); }}
          onError={onError}
        />
      )}
    </>
  );
}

function InfoRow({ icon, label, value }: { icon: ReactNode; label: string; value: string }) {
  return (
    <div className="group-row info-row">
      <span className="info-icon">{icon}</span>
      <span className="info-label">{label}</span>
      <span className="val">{value}</span>
    </div>
  );
}

/* ---------- Sozlamalar: kaloriya va makrolar ---------- */
function SettingsSheet({ me, onClose, onSaved, onError }: {
  me: Me; onClose: () => void; onSaved: (m: Me) => void; onError: (msg: string) => void;
}) {
  const [goal, setGoal] = useState(String(me.daily_kcal_goal));
  const [protein, setProtein] = useState(me.protein_goal ? String(me.protein_goal) : "");
  const [fat, setFat] = useState(me.fat_goal ? String(me.fat_goal) : "");
  const [carbs, setCarbs] = useState(me.carbs_goal ? String(me.carbs_goal) : "");
  const [busy, setBusy] = useState(false);

  const goalNum = Number(goal);
  const valid = goalNum >= 500 && goalNum <= 10000;
  const opt = (v: string) => (v.trim() === "" ? null : Number(v));
  const initial = (v: number | null) => (v ? String(v) : "");
  const dirty = goal !== String(me.daily_kcal_goal) || protein !== initial(me.protein_goal)
    || fat !== initial(me.fat_goal) || carbs !== initial(me.carbs_goal);

  async function save() {
    setBusy(true);
    try {
      const updated = await api.updateMe({
        daily_kcal_goal: goalNum, protein_goal: opt(protein), fat_goal: opt(fat), carbs_goal: opt(carbs),
      });
      haptic.success();
      onSaved(updated);
    } catch (e) {
      haptic.error();
      onError(e instanceof ApiError ? e.message : "Saqlab bo'lmadi");
      setBusy(false);
    }
  }

  const digits = (set: (v: string) => void) => (e: React.ChangeEvent<HTMLInputElement>) =>
    set(e.target.value.replace(/\D/g, "").slice(0, 5));

  return (
    <Sheet onClose={onClose}>
      <h2>Sozlamalar</h2>

      <div className="sheet-label">Kunlik kaloriya</div>
      <div className="card group inset">
        <label className="group-row field">
          <span>Kaloriya</span>
          <span className="field-value">
            <input inputMode="numeric" value={goal} onChange={digits(setGoal)} />
            <em>kkal</em>
          </span>
        </label>
        <div className="presets">
          {[1500, 1800, 2000, 2200, 2500, 3000].map((v) => (
            <button key={v} className={`preset ${goalNum === v ? "on" : ""}`} onClick={() => { haptic.tap(); setGoal(String(v)); }}>
              {n0(v)}
            </button>
          ))}
        </div>
        {!valid && <p className="group-error">500 dan 10000 gacha bo'lishi kerak</p>}
      </div>

      <div className="sheet-label">Makrolar · ixtiyoriy</div>
      <div className="card group inset">
        <MacroField label="Oqsil" placeholder="120" value={protein} onChange={digits(setProtein)} />
        <MacroField label="Yog'" placeholder="70" value={fat} onChange={digits(setFat)} />
        <MacroField label="Uglevod" placeholder="250" value={carbs} onChange={digits(setCarbs)} />
      </div>

      <button className="btn profile-save" disabled={!valid || busy || !dirty} onClick={save}>Saqlash</button>

      <p className="hint profile-tz">
        Vaqt zonasi: {me.timezone} · yangi kun yarim tunda boshlanadi
      </p>
    </Sheet>
  );
}

function MacroField({ label, placeholder, value, onChange }: {
  label: string; placeholder: string; value: string; onChange: (e: React.ChangeEvent<HTMLInputElement>) => void;
}) {
  return (
    <label className="group-row field">
      <span>{label}</span>
      <span className="field-value">
        <input inputMode="numeric" placeholder={placeholder} value={value} onChange={onChange} />
        <em>g</em>
      </span>
    </label>
  );
}

function Skeleton() {
  return (
    <>
      <div className="skeleton" style={{ height: 28, width: 120, margin: "12px 4px 8px" }} />
      <div className="skeleton" style={{ height: 16, width: 160, margin: "0 4px 20px" }} />
      <div className="skeleton" style={{ height: 172, width: 172, borderRadius: "50%", marginBottom: 20 }} />
      <div className="skeleton" style={{ height: 92, marginBottom: 12 }} />
      <div className="skeleton" style={{ height: 84, marginBottom: 20 }} />
      <div className="card"><SkeletonRows /></div>
    </>
  );
}
