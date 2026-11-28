import { useEffect, useState } from "react";
import { api, ApiError } from "./api";
import { Macros, MealRow, Ring } from "./components";
import { dayTitle, n0, weekdayShort } from "./format";
import { haptic } from "./telegram";
import type { Day, Me, Meal, Week } from "./types";

/* ---------- Bugun ---------- */
export function TodayPage({ me, day, onEdit }: { me: Me; day: Day | null; onEdit: (m: Meal) => void }) {
  if (!day) return <Skeleton />;
  const left = day.goal_kcal - day.totals.kcal;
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
            <div className="hint">{left >= 0 ? "Yana yeyish mumkin" : "Maqsaddan oshdi"}</div>
            <div className={`big-left ${left < 0 ? "over" : ""}`}>{n0(Math.abs(left))} kkal</div>
            <div className="hint" style={{ marginTop: 6 }}>
              {day.meals.length} ta ovqat · maqsad {n0(day.goal_kcal)}
            </div>
          </div>
        </div>
        <Macros totals={day.totals} goals={{ protein: me.protein_goal, fat: me.fat_goal, carbs: me.carbs_goal }} />
      </div>

      <div className="section-title">Bugun yeganlaringiz</div>
      <div className="card">
        {day.meals.length === 0 ? (
          <div className="empty">
            <div className="emoji">🍽</div>
            <p>Hali hech narsa qo'shilmagan.<br />Ovqatni rasmga oling — qolganini AI qiladi.</p>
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
const PLOT_H = 130;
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

  if (error) return <div className="card empty"><p>⚠️ {error}</p></div>;
  if (!week) return <Skeleton />;

  const today = week.days[week.days.length - 1].date;
  const max = Math.max(week.goal_kcal * 1.15, ...week.days.map((d) => d.totals.kcal));
  const logged = week.days.filter((d) => d.meals_count > 0);
  const onTarget = logged.filter((d) => d.totals.kcal <= week.goal_kcal).length;

  return (
    <>
      <div className="header"><h1>Tarix</h1><span className="hint">Oxirgi 7 kun</span></div>

      <div className="stats3" style={{ marginBottom: 12 }}>
        <div className="stat"><small>O'rtacha</small><b>{n0(week.average_kcal)}</b></div>
        <div className="stat"><small>Maqsad</small><b>{n0(week.goal_kcal)}</b></div>
        <div className="stat"><small>Me'yorda</small><b>{onTarget}/{logged.length || 0}</b></div>
      </div>

      <div className="card">
        <div className="chart">
          <div className="goal-line" style={{ bottom: LABEL_H + (week.goal_kcal / max) * PLOT_H }}>
            <span>{n0(week.goal_kcal)}</span>
          </div>
          {week.days.map((d) => {
            const h = Math.max(4, (d.totals.kcal / max) * PLOT_H);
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
            {dayTitle(selected, today)} · {day ? `${n0(day.totals.kcal)} kkal` : "…"}
          </div>
          <div className="card">
            {!day ? <div className="skeleton" style={{ height: 48 }} /> : day.meals.length === 0 ? (
              <div className="empty"><p>Bu kunda yozuv yo'q</p></div>
            ) : (
              day.meals.map((m) => <MealRow key={m.id} meal={m} timeZone={me.timezone} />)
            )}
          </div>
        </>
      )}
    </>
  );
}

/* ---------- Sozlamalar ---------- */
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
      <div className="header"><h1>Sozlamalar</h1></div>

      <div className="section-title">Profil</div>
      <div className="card">
        <div style={{ fontSize: 18, fontWeight: 700, marginBottom: 6 }}>
          {me.first_name} {me.last_name || ""}
        </div>
        <div className="profile-row"><span>Yosh · jins</span><b>{me.age} · {me.sex === "female" ? "Ayol" : "Erkak"}</b></div>
        <div className="profile-row"><span>Bo'y · vazn</span><b>{me.height_cm} sm · {me.weight_kg} kg</b></div>
        <div className="profile-row">
          <span>Maqsad</span>
          <b>{me.goal ? GOAL_LABEL[me.goal] : "—"}{me.target_weight_kg ? ` → ${me.target_weight_kg} kg` : ""}</b>
        </div>
        <div className="profile-row"><span>Faollik</span><b>{me.activity ? ACTIVITY_LABEL[me.activity] : "—"}</b></div>
        <button className="btn secondary" style={{ marginTop: 12 }} onClick={() => { haptic.tap(); onEditProfile(); }}>
          ✏️ Profilni tahrirlash
        </button>
        <p className="hint" style={{ margin: "8px 0 0", textAlign: "center" }}>
          Vazn o'zgarganda yangilang — kunlik me'yor qayta hisoblanadi
        </p>
      </div>

      <div className="section-title">Kunlik kaloriya maqsadi</div>
      <div className="card">
        <div className="field">
          <span>Kaloriya, kkal</span>
          <input inputMode="numeric" value={goal} onChange={digits(setGoal)} />
        </div>
        <div className="chips" style={{ marginTop: 12, marginBottom: 0 }}>
          {[1500, 1800, 2000, 2200, 2500, 3000].map((v) => (
            <button key={v} className={`chip ${goalNum === v ? "on" : ""}`} onClick={() => { haptic.tap(); setGoal(String(v)); }}>
              {v}
            </button>
          ))}
        </div>
        {!valid && <p className="hint" style={{ color: "var(--danger)" }}>500 dan 10000 gacha bo'lishi kerak</p>}
      </div>

      <div className="section-title">Makro maqsadlar (ixtiyoriy)</div>
      <div className="card">
        <div className="field"><span>Oqsil, g</span><input inputMode="numeric" placeholder="120" value={protein} onChange={digits(setProtein)} /></div>
        <div className="field"><span>Yog', g</span><input inputMode="numeric" placeholder="70" value={fat} onChange={digits(setFat)} /></div>
        <div className="field"><span>Uglevod, g</span><input inputMode="numeric" placeholder="250" value={carbs} onChange={digits(setCarbs)} /></div>
      </div>

      <button className="btn" disabled={!valid || busy} onClick={save}>Saqlash</button>

      <p className="hint" style={{ textAlign: "center", marginTop: 20 }}>
        Vaqt zonasi: {me.timezone} · yangi kun yarim tunda boshlanadi
      </p>
    </>
  );
}

function Skeleton() {
  return (
    <>
      <div className="skeleton" style={{ height: 32, width: 140, margin: "6px 4px 14px" }} />
      <div className="skeleton" style={{ height: 210, marginBottom: 12 }} />
      <div className="skeleton" style={{ height: 160 }} />
    </>
  );
}
