import { useEffect, useState } from "react";
import { api, ApiError } from "./api";
import { IconCamera, IconChevron, Macros, MealRow, Ring, SkeletonRows } from "./components";
import { dayTitle, n0, weekdayShort } from "./format";
import { haptic } from "./telegram";
import type { Day, Me, Meal, Week } from "./types";

/* ---------- Bugun ---------- */
export function TodayPage({ me, day, onEdit }: { me: Me; day: Day | null; onEdit: (m: Meal) => void }) {
  if (!day) return <Skeleton />;
  return (
    <>
      <div className="header">
        <h1>Bugun</h1>
        <span className="hint">{dayTitle(day.date)}</span>
      </div>

      <div className="card">
        <div className="ring-card">
          <Ring value={day.totals.kcal} goal={day.goal_kcal} />
          <div className="ring-side">
            <div className="figure"><small>Yedingiz</small><b>{n0(day.totals.kcal)} <span>kkal</span></b></div>
            <div className="figure"><small>Maqsad</small><b>{n0(day.goal_kcal)} <span>kkal</span></b></div>
          </div>
        </div>
        <Macros totals={day.totals} goals={{ protein: me.protein_goal, fat: me.fat_goal, carbs: me.carbs_goal }} />
      </div>

      <div className="section-title">
        Ovqatlar
        {day.meals.length > 0 && <span className="hint">{day.meals.length} ta</span>}
      </div>
      <div className="card">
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
  const [week, setWeek] = useState<Week | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [day, setDay] = useState<Day | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.week().then((w) => {
      setWeek(w);
      setSelected((s) => s ?? w.days[w.days.length - 1].date);
    }).catch((e) => setError(e instanceof ApiError ? e.message : "Yuklab bo'lmadi"));
  }, [refreshKey]);

  useEffect(() => {
    if (!selected) return;
    setDay(null);
    api.day(selected).then(setDay).catch(() => setDay(null));
  }, [selected, refreshKey]);

  if (error) return <div className="card empty"><p>{error}</p></div>;
  if (!week) return <Skeleton />;

  const today = week.days[week.days.length - 1].date;
  const max = Math.max(week.goal_kcal * 1.15, ...week.days.map((d) => d.totals.kcal));
  const logged = week.days.filter((d) => d.meals_count > 0);
  const onTarget = logged.filter((d) => d.totals.kcal <= week.goal_kcal).length;

  return (
    <>
      <div className="header"><h1>Tarix</h1><span className="hint">Oxirgi 7 kun</span></div>

      <div className="stats3">
        <div className="stat"><small>O'rtacha</small><b>{n0(week.average_kcal)}</b></div>
        <div className="stat"><small>Maqsad</small><b>{n0(week.goal_kcal)}</b></div>
        <div className="stat"><small>Me'yorda</small><b>{onTarget}/{logged.length || 0}<span> kun</span></b></div>
      </div>

      <div className="card">
        <div className="chart">
          <div className="goal-line" style={{ bottom: LABEL_H + (week.goal_kcal / max) * PLOT_H }}>
            <span>{n0(week.goal_kcal)}</span>
          </div>
          {week.days.map((d) => {
            const h = d.totals.kcal === 0 ? 3 : Math.max(4, (d.totals.kcal / max) * PLOT_H);
            const cls = d.totals.kcal === 0 ? "zero" : d.totals.kcal > week.goal_kcal ? "over" : "";
            return (
              <button
                key={d.date}
                className={`chart-col ${d.date === selected ? "selected" : ""} ${d.date === today ? "today" : ""}`}
                onClick={() => { haptic.tap(); setSelected(d.date); }}
                aria-label={`${d.date}: ${n0(d.totals.kcal)} kkal`}
              >
                <div className={`chart-bar ${cls}`} style={{ height: h }} />
                <small>{weekdayShort(d.date)}</small>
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
          <div className="card">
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

export function SettingsPage({ me, onSaved, onError, onEditProfile }: {
  me: Me; onSaved: (m: Me) => void; onError: (msg: string) => void; onEditProfile: () => void;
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
    } finally {
      setBusy(false);
    }
  }

  const digits = (set: (v: string) => void) => (e: React.ChangeEvent<HTMLInputElement>) =>
    set(e.target.value.replace(/\D/g, "").slice(0, 5));

  return (
    <>
      <div className="header"><h1>Profil</h1></div>

      <div className="card group">
        <div className="group-row profile-head">
          <span className="avatar">{(me.first_name || "?").trim().charAt(0).toUpperCase()}</span>
          <span className="profile-name">{me.first_name} {me.last_name || ""}</span>
        </div>
        <div className="group-row"><span>Yosh · jins</span><span className="val">{me.age} · {me.sex === "female" ? "Ayol" : "Erkak"}</span></div>
        <div className="group-row"><span>Bo'y · vazn</span><span className="val">{me.height_cm} sm · {me.weight_kg} kg</span></div>
        <div className="group-row">
          <span>Maqsad</span>
          <span className="val">{me.goal ? GOAL_LABEL[me.goal] : "—"}{me.target_weight_kg ? ` → ${me.target_weight_kg} kg` : ""}</span>
        </div>
        <div className="group-row"><span>Faollik</span><span className="val">{me.activity ? ACTIVITY_LABEL[me.activity] : "—"}</span></div>
        <button className="group-row group-link" onClick={() => { haptic.tap(); onEditProfile(); }}>
          Profilni tahrirlash <IconChevron dir="right" />
        </button>
      </div>
      <p className="group-foot">Vazn o'zgarganda yangilang — kunlik me'yor qayta hisoblanadi</p>

      <div className="section-title">Kunlik kaloriya</div>
      <div className="card group">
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

      <div className="section-title">Makrolar · ixtiyoriy</div>
      <div className="card group">
        <MacroField label="Oqsil" placeholder="120" value={protein} onChange={digits(setProtein)} />
        <MacroField label="Yog'" placeholder="70" value={fat} onChange={digits(setFat)} />
        <MacroField label="Uglevod" placeholder="250" value={carbs} onChange={digits(setCarbs)} />
      </div>

      <button className="btn profile-save" disabled={!valid || busy || !dirty} onClick={save}>Saqlash</button>

      <p className="hint profile-tz">
        Vaqt zonasi: {me.timezone} · yangi kun yarim tunda boshlanadi
      </p>
    </>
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
      <div className="skeleton" style={{ height: 28, width: 120, margin: "8px 4px 16px" }} />
      <div className="skeleton" style={{ height: 236, marginBottom: 12 }} />
      <div className="card"><SkeletonRows /></div>
    </>
  );
}
