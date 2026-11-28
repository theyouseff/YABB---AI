import { useEffect, useMemo, useState, type ReactNode } from "react";
import { api, ApiError } from "./api";
import { IconChevron } from "./components";
import { n0 } from "./format";
import { haptic, tg } from "./telegram";
import { advice, assess, goalWarning, targetError, targetNote, type Body } from "./body";
import type { Activity, GainType, Goal, Me, Pace, Plan, ProfileIn, Sex } from "./types";

type Draft = {
  first_name: string;
  last_name: string;
  sex: Sex | null;
  age: string;
  height_cm: string;
  weight_kg: string;
  goal: Goal | null;
  target_weight_kg: string;
  pace: Pace;
  gain_type: GainType | null;
  activity: Activity | null;
};

const STEPS = ["name", "about", "body", "goal", "gaintype", "target", "activity", "pace", "plan"] as const;
type Step = (typeof STEPS)[number];

const num = (s: string) => Number(s.replace(",", "."));
const decimal = (v: string) => v.replace(/[^\d.,]/g, "").slice(0, 5);

const GOALS: { id: Goal; title: string; sub: string }[] = [
  { id: "lose", title: "Ozish", sub: "Vaznni kamaytirish" },
  { id: "maintain", title: "Vaznni saqlash", sub: "Hozirgi vaznda qolish" },
  { id: "gain", title: "Semirish", sub: "Vazn va mushak olish" },
];

const PACE_INFO: Record<Pace, { title: string; lose: string; muscle: string; mass: string }> = {
  slow: { title: "Sekin", lose: "Oson, ochlik sezilmaydi", muscle: "Deyarli faqat mushak", mass: "Oshqozonga oson" },
  normal: { title: "O'rtacha", lose: "Ko'pchilik uchun eng yaxshisi", muscle: "Mushak + ozgina yog'", mass: "Ko'pchilik uchun eng yaxshisi" },
  fast: { title: "Tez", lose: "Intizom kerak, oqsil ko'proq", muscle: "Yog' ham ko'proq yig'iladi", mass: "Ko'p va tez-tez ovqatlanish kerak" },
};

const fmtKg = (x: number) => x.toLocaleString("ru-RU", { maximumFractionDigits: 2 });

const GAIN_TYPES: { id: GainType; title: string; sub: string; points: string[] }[] = [
  { id: "muscle", title: "Mushak massasi", sub: "Zalda shug'ullanaman — kuch va relyef kerak",
    points: ["Sekinroq: +0,2–0,4 kg/hafta, yog' kam yig'iladi", "Oqsil ko'p — 2 g/kg", "Haftada 3–4 marta kuch mashqi shart"] },
  { id: "mass", title: "Umumiy vazn", sub: "Juda ozg'inman — tezroq to'lishmoqchiman",
    points: ["Tezroq: +0,25–0,5 kg/hafta", "Kaloriyaga boy, oson yeyiladigan ovqatlar", "Mashq qilsangiz — ko'proq mushak bo'ladi"] },
];

const ACTIVITIES: { id: Activity; title: string; sub: string }[] = [
  { id: "low", title: "Kam", sub: "Asosan o'tirib ishlayman, sport deyarli yo'q" },
  { id: "medium", title: "O'rtacha", sub: "Kuniga 7–10 ming qadam yoki haftada 3–4 mashg'ulot" },
  { id: "high", title: "Ko'p", sub: "Jismoniy ish yoki deyarli har kuni sport" },
];

function draftFrom(me: Me): Draft {
  return {
    first_name: me.first_name || "",
    last_name: me.last_name || "",
    sex: me.sex,
    age: me.age ? String(me.age) : "",
    height_cm: me.height_cm ? String(me.height_cm) : "",
    weight_kg: me.weight_kg ? String(me.weight_kg) : "",
    goal: me.goal,
    target_weight_kg: me.target_weight_kg ? String(me.target_weight_kg) : "",
    pace: me.pace || "normal",
    gain_type: me.gain_type ?? null,
    activity: me.activity,
  };
}

function toProfile(d: Draft): ProfileIn {
  return {
    first_name: d.first_name.trim(),
    last_name: d.last_name.trim(),
    sex: d.sex!,
    age: Math.round(num(d.age)),
    height_cm: num(d.height_cm),
    weight_kg: num(d.weight_kg),
    goal: d.goal!,
    target_weight_kg: d.goal === "maintain" ? null : num(d.target_weight_kg),
    pace: d.pace,
    gain_type: d.gain_type ?? "muscle",
    activity: d.activity!,
  };
}

const bodyOf = (d: Draft): Body | null => assess(num(d.weight_kg), num(d.height_cm), num(d.age) || undefined);

/** Har bir qadam uchun xato matni (bo'sh bo'lsa — davom etish mumkin) */
function validate(step: Step, d: Draft): string {
  const w = num(d.weight_kg);
  switch (step) {
    case "name":
      return d.first_name.trim() ? "" : "Ismingizni kiriting";
    case "about":
      if (!d.sex) return "Jinsingizni tanlang";
      if (!d.age) return "Yoshingizni kiriting";
      return num(d.age) >= 12 && num(d.age) <= 100 ? "" : "Yosh 12 dan 100 gacha bo'lishi kerak";
    case "body":
      if (!d.height_cm) return "Bo'yingizni kiriting";
      if (!(num(d.height_cm) >= 100 && num(d.height_cm) <= 250)) return "Bo'y 100–250 sm oralig'ida bo'lishi kerak";
      if (!d.weight_kg) return "Vazningizni kiriting";
      return w >= 30 && w <= 300 ? "" : "Vazn 30–300 kg oralig'ida bo'lishi kerak";
    case "goal": {
      if (!d.goal) return "Maqsadni tanlang";
      const warn = goalWarning(bodyOf(d), d.goal);
      return warn?.block ? warn.text : "";
    }
    case "target": {
      const t = num(d.target_weight_kg);
      if (!(t >= 30 && t <= 300)) return "Maqsad vaznini kiriting (30–300 kg)";
      if (d.goal === "lose" && t >= w) return `Ozish uchun ${n0(w)} kg dan kam bo'lishi kerak`;
      if (d.goal === "gain" && t <= w) return `Semirish uchun ${n0(w)} kg dan ko'p bo'lishi kerak`;
      return targetError(bodyOf(d), d.goal, t);
    }
    case "gaintype":
      return d.gain_type ? "" : "Qanday vazn olmoqchisiz — tanlang";
    case "activity":
      return d.activity ? "" : "Faollik darajasini tanlang";
    default:
      return "";
  }
}

export default function Onboarding({ me, editing, onDone, onCancel }: {
  me: Me;
  editing?: boolean;
  onDone: (me: Me) => void;
  onCancel?: () => void;
}) {
  const [d, setD] = useState<Draft>(() => draftFrom(me));
  const [i, setI] = useState(0);
  const [touched, setTouched] = useState(false);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [busy, setBusy] = useState(false);
  const [serverError, setServerError] = useState("");

  // Vaznni saqlashda maqsad vazni va tezlik so'ralmaydi
  const steps = useMemo(() => STEPS.filter((s) =>
    s === "gaintype" ? d.goal === "gain" : (s !== "target" && s !== "pace") || d.goal !== "maintain"), [d.goal]);
  const step = steps[Math.min(i, steps.length - 1)];
  const error = validate(step, d);
  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setD((x) => ({ ...x, [k]: v }));

  // Tezlik va oxirgi qadamda rejani serverdan hisoblab olamiz (formula bitta joyda — backend'da)
  useEffect(() => {
    if (step !== "plan" && step !== "pace") return;
    setPlan(null);
    setServerError("");
    api.previewPlan(toProfile(d)).then(setPlan).catch((e) => setServerError(e instanceof ApiError ? e.message : "Hisoblab bo'lmadi"));
  }, [step]); // eslint-disable-line react-hooks/exhaustive-deps

  const back = () => {
    haptic.tap();
    setTouched(false);
    if (i === 0) onCancel?.();
    else setI(i - 1);
  };

  // Telegram tizim "Orqaga" tugmasi
  useEffect(() => {
    const bb = tg?.BackButton;
    if (!bb) return;
    if (i > 0 || onCancel) { bb.show(); bb.onClick(back); } else bb.hide();
    return () => { bb.offClick(back); bb.hide(); };
  });

  async function next() {
    setTouched(true);
    if (error) { haptic.error(); return; }
    haptic.tap();
    setTouched(false);
    if (step !== "plan") {
      // Maqsad hali tanlanmagan bo'lsa — vazn holatiga qarab tavsiya etilganini oldindan belgilaymiz
      if (step === "body" && !d.goal && body) set("goal", body.suggestedGoal);
      // Juda ozg'in (BMI < 18.5) — "Umumiy vazn", qolganlarga — "Mushak massasi" tavsiya
      if (step === "goal" && d.goal === "gain" && !d.gain_type) {
        set("gain_type", body && (body.category === "under" || body.category === "severe_under") ? "mass" : "muscle");
      }
      setI(i + 1);
      return;
    }
    setBusy(true);
    try {
      const res = await api.saveProfile(toProfile(d));
      haptic.success();
      onDone(res.me);
    } catch (e) {
      haptic.error();
      setServerError(e instanceof ApiError ? e.message : "Saqlab bo'lmadi");
      setBusy(false);
    }
  }

  const weight = num(d.weight_kg);
  const diff = num(d.target_weight_kg) - weight;
  const body = bodyOf(d);
  const goalWarn = goalWarning(body, d.goal);

  return (
    <div className="onb">
      <div className="onb-top">
        {(i > 0 || onCancel) ? <button className="onb-back" onClick={back} aria-label="Orqaga"><IconChevron dir="left" /></button> : <span className="onb-back" />}
        <div className="onb-progress"><i style={{ width: `${((i + 1) / steps.length) * 100}%` }} /></div>
        <span className="hint onb-count">{i + 1}/{steps.length}</span>
      </div>

      <div className="onb-body" key={step}>
        {step === "name" && (
          <Q title={editing ? "Profilni tahrirlash" : "Keling, tanishaylik"}
             sub={editing ? "O'zgargan ma'lumotlarni yangilang" : "Akkauntingiz shu ma'lumotlar bilan ochiladi"}>
            <Input label="Ism" value={d.first_name} onChange={(v) => set("first_name", v)} autoFocus />
            <Input label="Familiya" value={d.last_name} onChange={(v) => set("last_name", v)} placeholder="ixtiyoriy" />
          </Q>
        )}

        {step === "about" && (
          <Q title="O'zingiz haqingizda" sub="Kaloriya me'yori jins va yoshga bog'liq">
            <div className="options two">
              <Option on={d.sex === "male"} onClick={() => set("sex", "male")} title="Erkak" />
              <Option on={d.sex === "female"} onClick={() => set("sex", "female")} title="Ayol" />
            </div>
            <Input label="Yoshingiz" value={d.age} onChange={(v) => set("age", v.replace(/\D/g, "").slice(0, 3))} numeric suffix="yosh" />
          </Q>
        )}

        {step === "body" && (
          <Q title="Bo'y va vazn" sub="Hozirgi o'lchamlaringiz">
            <Input label="Bo'yingiz" value={d.height_cm} onChange={(v) => set("height_cm", decimal(v))} numeric suffix="sm" placeholder="175" />
            <Input label="Vazningiz" value={d.weight_kg} onChange={(v) => set("weight_kg", decimal(v))} numeric suffix="kg" placeholder="75" />
            {body && <BodyCard body={body} weight={weight} height={num(d.height_cm)} />}
          </Q>
        )}

        {step === "goal" && (
          <Q title="Maqsadingiz qanday?" sub="Kunlik kaloriya shunga qarab hisoblanadi">
            <div className="options">
              {GOALS.map((g) => (
                <Option key={g.id} on={d.goal === g.id} onClick={() => set("goal", g.id)} title={g.title} sub={g.sub} radio
                  badge={body && body.category !== "teen" && body.suggestedGoal === g.id ? "Tavsiya" : undefined} />
              ))}
            </div>
            {goalWarn && <p className={`body-warn ${goalWarn.block ? "block" : ""}`}>{goalWarn.text}</p>}
          </Q>
        )}

        {step === "gaintype" && (
          <Q title="Qanday vazn olmoqchisiz?" sub="Kaloriya, oqsil va ratsion shunga qarab tuziladi">
            <div className="options">
              {GAIN_TYPES.map((g) => {
                const recommended = body && body.category !== "teen"
                  && ((g.id === "mass") === (body.category === "under" || body.category === "severe_under"));
                return (
                  <button key={g.id} className={`option gain-option ${d.gain_type === g.id ? "on" : ""}`}
                    onClick={() => { haptic.tap(); set("gain_type", g.id); }}>
                    <span className="option-text">
                      <b>{g.title}{recommended && <span className="option-badge">Tavsiya</span>}</b>
                      <small>{g.sub}</small>
                      <ul className="gain-points">{g.points.map((pt) => <li key={pt}>{pt}</li>)}</ul>
                    </span>
                    <span className="option-radio" aria-hidden />
                  </button>
                );
              })}
            </div>
          </Q>
        )}

        {step === "target" && d.goal && d.goal !== "maintain" && (
          <Q title={d.goal === "lose" ? "Necha kilogrammgacha ozmoqchisiz?" : "Necha kilogrammgacha semirmoqchisiz?"}
             sub={`Hozir: ${d.weight_kg} kg`}>
            <Input label="Maqsad vazni" value={d.target_weight_kg} onChange={(v) => set("target_weight_kg", decimal(v))} numeric suffix="kg" autoFocus
              placeholder={String(Math.round(weight + (d.goal === "lose" ? -5 : 5)))} />
            {body?.suggestedTarget != null && body.suggestedGoal === d.goal && String(body.suggestedTarget) !== d.target_weight_kg && (
              <button className="chip body-chip" onClick={() => { haptic.tap(); set("target_weight_kg", String(body.suggestedTarget)); }}>
                Tavsiya: {body.suggestedTarget} kg{body.category.startsWith("obese") ? " (birinchi bosqich)" : ""}
              </button>
            )}
            {Number.isFinite(diff) && d.target_weight_kg && !validate("target", d) && (
              <div className="onb-diff">{diff > 0 ? "+" : "−"}{n0(Math.abs(diff))} kg</div>
            )}
            {d.target_weight_kg && !validate("target", d) && targetNote(body, d.goal, num(d.target_weight_kg), num(d.height_cm)) && (
              <p className="body-warn">{targetNote(body, d.goal, num(d.target_weight_kg), num(d.height_cm))}</p>
            )}
          </Q>
        )}

        {step === "activity" && (
          <Q title="Kuniga qancha harakat qilasiz?" sub="Sport va kundalik yurish">
            <div className="options">
              {ACTIVITIES.map((a) => (
                <Option key={a.id} on={d.activity === a.id} onClick={() => set("activity", a.id)} title={a.title} sub={a.sub} radio />
              ))}
            </div>
          </Q>
        )}

        {step === "pace" && d.goal && d.goal !== "maintain" && (
          <Q title="Qanday tezlikda?" sub={d.goal === "lose" ? "Tezlik vazningizga qarab hisoblanadi — xavfsiz chegarada"
            : d.gain_type === "mass" ? "Tezroq to'lishish uchun — kaloriya ko'proq" : "Mushak uchun sekinroq — yog' kam yig'iladi"}>
            {!plan && !serverError && <div className="skeleton" style={{ height: 260 }} />}
            {plan?.options && (
              <div className="options pace-options">
                {plan.options.map((o) => (
                  <button key={o.pace} className={`option pace-option ${d.pace === o.pace ? "on" : ""}`}
                    onClick={() => { haptic.tap(); set("pace", o.pace); }}>
                    <span className="option-text">
                      <b>
                        {PACE_INFO[o.pace].title}
                        {o.pace === "normal" && <span className="option-badge">Tavsiya</span>}
                      </b>
                      <small>{PACE_INFO[o.pace][d.goal === "lose" ? "lose" : d.gain_type === "mass" ? "mass" : "muscle"]}</small>
                    </span>
                    <span className="pace-nums">
                      <b>{n0(o.daily_kcal)}<small> kkal</small></b>
                      <small>
                        {d.goal === "lose" ? "−" : "+"}{fmtKg(o.kg_per_week)} kg/hafta
                        {o.weeks_to_target != null && ` · ${o.weeks_to_target} hafta`}
                      </small>
                    </span>
                    <span className="option-radio" aria-hidden />
                  </button>
                ))}
              </div>
            )}
            {plan?.options?.find((o) => o.pace === d.pace)?.limited && (
              <p className="body-warn">Xavfsizlik uchun kamomad chegaralangan — bundan tezroq ozish mushak va sog'liqqa zarar.</p>
            )}
          </Q>
        )}

        {step === "plan" && (
          <Q title={`${d.first_name.trim()}, rejangiz tayyor`} sub="Kunlik me'yoringiz">
            {!plan && !serverError && <div className="skeleton" style={{ height: 220 }} />}
            {plan && (
              <>
                <div className="plan-hero">
                  <b>{n0(plan.daily_kcal)}</b>
                  <span>kkal / kun</span>
                </div>
                <div className="stats3">
                  <div className="stat"><small className="mdot"><i style={{ background: "var(--protein)" }} />Oqsil</small><b>{plan.protein_g}<span> g</span></b></div>
                  <div className="stat"><small className="mdot"><i style={{ background: "var(--fat)" }} />Yog'</small><b>{plan.fat_g}<span> g</span></b></div>
                  <div className="stat"><small className="mdot"><i style={{ background: "var(--carbs)" }} />Uglevod</small><b>{plan.carbs_g}<span> g</span></b></div>
                </div>
                <div className="card plan-notes">
                  {d.goal !== "maintain" && plan.weeks_to_target != null && (
                    <p>{d.target_weight_kg} kg ga taxminan <b>{plan.weeks_to_target} haftada</b> ({Math.max(1, Math.round(plan.weeks_to_target / 4.3))} oy) yetasiz — haftasiga ~{plan.kg_per_week} kg</p>
                  )}
                  {d.goal === "maintain" && <p>Shu me'yorda vazningiz o'zgarmay turadi</p>}
                  <p>Organizm sarfi: kuniga ~{n0(plan.tdee)} kkal</p>
                  {d.goal === "gain" && d.gain_type !== "mass" && (
                    <p>Mushak o'sishi uchun haftada 3–4 marta kuch mashqi shart — reja kerak bo'lsa, AI trenerdan so'rang.</p>
                  )}
                  {body && body.category !== "teen" && (
                    <p>BMI {body.bmi} — {body.label} · sog'lom vazn {body.healthyMin}–{body.healthyMax} kg</p>
                  )}
                  {plan.limited_by_minimum && <p className="note-warn">Xavfsizlik uchun kamomad chegaralangan (mushak va sog'liq uchun), shuning uchun tezlik tanlanganidan biroz sekinroq.</p>}
                </div>
                <p className="hint" style={{ textAlign: "center" }}>Keyin Profil bo'limidan istalgan vaqt o'zgartirish mumkin</p>
              </>
            )}
          </Q>
        )}
      </div>

      <div className="onb-footer">
        {(touched && error) || serverError ? <div className="onb-error">{serverError || error}</div> : null}
        <button className="btn" disabled={busy || (step === "plan" && !plan)} onClick={next}>
          {step === "plan" ? (busy ? "Saqlanmoqda…" : editing ? "Saqlash" : "Boshlash") : "Davom etish"}
        </button>
      </div>
    </div>
  );
}

/* ---------- Kichik qismlar ---------- */
function Q({ title, sub, children }: { title: string; sub?: string; children: ReactNode }) {
  return (
    <>
      <h1 className="onb-title">{title}</h1>
      {sub && <p className="hint onb-sub">{sub}</p>}
      {children}
    </>
  );
}

function Input({ label, value, onChange, numeric, suffix, placeholder, autoFocus }: {
  label: string; value: string; onChange: (v: string) => void;
  numeric?: boolean; suffix?: string; placeholder?: string; autoFocus?: boolean;
}) {
  return (
    <label className="onb-input">
      <span>{label}</span>
      <div>
        <input value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder}
          inputMode={numeric ? "decimal" : "text"} autoFocus={autoFocus} maxLength={numeric ? 5 : 64} />
        {suffix && <em>{suffix}</em>}
      </div>
    </label>
  );
}

function Option({ on, onClick, title, sub, compact, badge, radio }: {
  on: boolean; onClick: () => void; title: string; sub?: string; compact?: boolean; badge?: string; radio?: boolean;
}) {
  return (
    <button className={`option ${on ? "on" : ""} ${compact ? "compact" : ""}`} onClick={() => { haptic.tap(); onClick(); }}>
      <span className="option-text">
        <b>{title}{badge && <span className="option-badge">{badge}</span>}</b>
        {sub && <small>{sub}</small>}
      </span>
      {radio && <span className="option-radio" />}
    </button>
  );
}

/** Bo'y va vazn kiritilishi bilan chiqadigan baho kartasi */
function BodyCard({ body, weight, height }: { body: Body; weight: number; height: number }) {
  const { status, tip } = advice(body, weight);
  // BMI shkalasidagi o'rin: 15 … 45
  const pos = Math.min(100, Math.max(0, ((body.bmi - 15) / 30) * 100));
  return (
    <div className={`body-card ${body.level}`}>
      <div className="body-head">
        {body.category !== "teen" && <div className="body-bmi"><b>{body.bmi}</b><small>BMI</small></div>}
        <div>
          <div className="body-label">{body.label}</div>
          <div className="hint">Bo'yingiz {n0(height)} sm uchun sog'lom vazn: <b>{body.healthyMin}–{body.healthyMax} kg</b></div>
        </div>
      </div>
      {body.category !== "teen" && (
        <div className="body-scale" aria-hidden><i style={{ left: `${pos}%` }} /></div>
      )}
      <p className="body-status">{status}</p>
      <p className="body-tip">{tip}</p>
      {body.seeDoctor && (
        <p className="body-warn">
          {body.category === "severe_under"
            ? "Bunday ozg'inlikda shifokorga ko'rining — sababini aniqlash muhim."
            : "Bunday vaznda o'zgarishni shifokor bilan kelishib boshlang — qon bosimi va qandni tekshirtiring."}
        </p>
      )}
    </div>
  );
}
