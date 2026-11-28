/** Bo'y va vazn bo'yicha baho (BMI, JSST tasnifi) va tavsiya.
 *  Backend'dagi app/body.py bilan bir xil mantiq — anketada darhol (internetsiz) ko'rsatish uchun. */
import type { Goal } from "./types";

export type BodyCategory = "severe_under" | "under" | "normal" | "over" | "obese1" | "obese2" | "obese3" | "teen";

export type Body = {
  bmi: number;
  category: BodyCategory;
  label: string;
  level: "good" | "warn" | "high" | "danger" | "info";
  healthyMin: number;
  healthyMax: number;
  suggestedGoal: Goal;
  suggestedTarget: number | null;
  seeDoctor: boolean;
};

const LABEL: Record<BodyCategory, string> = {
  severe_under: "Vazn juda kam",
  under: "Vazn yetishmaydi",
  normal: "Me'yoriy vazn",
  over: "Ortiqcha vazn",
  obese1: "I daraja semizlik",
  obese2: "II daraja semizlik",
  obese3: "III daraja semizlik",
  teen: "18 yoshgacha",
};

const LEVEL: Record<BodyCategory, Body["level"]> = {
  severe_under: "danger", under: "warn", normal: "good", over: "warn",
  obese1: "high", obese2: "danger", obese3: "danger", teen: "info",
};

const weightAt = (bmi: number, heightCm: number) => bmi * (heightCm / 100) ** 2;

export function assess(weightKg: number, heightCm: number, age?: number): Body | null {
  if (!(weightKg >= 30 && weightKg <= 300 && heightCm >= 100 && heightCm <= 250)) return null;
  const bmi = weightKg / (heightCm / 100) ** 2;
  const lo = weightAt(18.5, heightCm);
  const hi = weightAt(24.9, heightCm);
  let category: BodyCategory;
  let goal: Goal = "maintain";
  let target: number | null = null;
  if (age !== undefined && age > 0 && age < 18) category = "teen";
  else if (bmi < 16) { category = "severe_under"; goal = "gain"; target = Math.round(lo); }
  else if (bmi < 18.5) { category = "under"; goal = "gain"; target = Math.round(lo); }
  else if (bmi < 25) category = "normal";
  else if (bmi < 30) { category = "over"; goal = "lose"; target = Math.round(hi); }
  else {
    category = bmi < 35 ? "obese1" : bmi < 40 ? "obese2" : "obese3";
    goal = "lose";
    target = Math.round(Math.max(hi, weightKg * 0.9)); // birinchi real bosqich: −10%
  }
  return {
    bmi: Math.round(bmi * 10) / 10,
    category,
    label: LABEL[category],
    level: LEVEL[category],
    healthyMin: Math.round(lo),
    healthyMax: Math.round(hi),
    suggestedGoal: goal,
    suggestedTarget: target,
    seeDoctor: category === "severe_under" || category === "obese2" || category === "obese3",
  };
}

/** Kartadagi qisqa tushuntirish: [holat, tavsiya] */
export function advice(b: Body, weightKg: number): { status: string; tip: string } {
  const over = Math.round(weightKg - b.healthyMax);
  const under = Math.round(b.healthyMin - weightKg);
  switch (b.category) {
    case "teen":
      return {
        status: "18 yoshgacha vazn yoshga mos jadval bo'yicha baholanadi.",
        tip: "Keskin parhez qilmang — me'yorni shifokor bilan aniqlashtiring. Ilova sog'lom ovqatlanishga yordam beradi.",
      };
    case "severe_under":
      return {
        status: `Me'yorgacha ${under} kg yetmaydi.`,
        tip: `Tavsiya: vazn olish, avval ${b.suggestedTarget} kg gacha. Bunday ozg'inlik immunitet va gormonlarga ta'sir qiladi.`,
      };
    case "under":
      return {
        status: `Me'yorgacha ${under} kg yetmaydi.`,
        tip: `Tavsiya: sekin-asta ${b.suggestedTarget} kg gacha vazn olish — oqsilli ovqat va kuch mashqlari bilan.`,
      };
    case "normal":
      return {
        status: "Siz sog'lom oraliqdasiz 👍",
        tip: "Tavsiya: vaznni saqlash. Xohlasangiz, mashq bilan tanani shaklga keltirasiz: yog' kamayadi, mushak ko'payadi.",
      };
    case "over":
      return {
        status: `Me'yordan ${over} kg ortiq.`,
        tip: `Tavsiya: ${b.suggestedTarget} kg gacha ozish. Sport bilan shug'ullansangiz va mushak ko'p bo'lsa, BMI biroz oshirib ko'rsatishi mumkin.`,
      };
    default: // obese1-3
      return {
        status: `Me'yordan ${over} kg ortiq.`,
        tip: `Tavsiya: ozish. Birinchi maqsad — ${b.suggestedTarget} kg (−10%). Shuning o'zi qon bosimi, qand va bo'g'imlarni sezilarli yengillashtiradi.`,
      };
  }
}

/** Maqsad tanlovi bo'yicha ogohlantirish. block=true — bu tanlov bilan davom etib bo'lmaydi. */
export function goalWarning(b: Body | null, goal: Goal | null): { text: string; block: boolean } | null {
  if (!b || !goal || b.category === "teen" || goal === b.suggestedGoal) return null;
  const under = b.category === "under" || b.category === "severe_under";
  const obese = b.category.startsWith("obese");
  if (goal === "lose" && under) return { text: "Vazningiz hozir ham me'yordan kam — ozish sog'liq uchun xavfli.", block: true };
  if (goal === "gain" && obese) {
    return { text: "⚠️ Vazningiz me'yordan ancha yuqori — semirish yurak va bo'g'imlarga og'irlik qiladi. Mushak olmoqchi bo'lsangiz, «Vaznni saqlash» + mashq yaxshiroq.", block: false };
  }
  if (goal === "gain" && b.category === "over") return { text: "⚠️ Vazningiz allaqachon me'yordan yuqori. Semirishdan ko'ra mushak uchun mashq qilgan ma'qul.", block: false };
  if (goal === "maintain" && obese) return { text: "💡 Hech bo'lmasa 10% ozish sog'lig'ingizga katta foyda beradi.", block: false };
  if (goal === "maintain" && under) return { text: `💡 ${b.healthyMin} kg gacha vazn olish sog'lig'ingiz uchun foydali bo'lardi.`, block: false };
  return null;
}

/** Maqsad vazni bo'yicha xavfsizlik: lose — sog'lom minimumdan past bo'lmasin. */
export function targetError(b: Body | null, goal: Goal | null, target: number): string {
  if (!b || goal !== "lose" || !Number.isFinite(target)) return "";
  return target < b.healthyMin - 0.5 ? `Bu vazn bo'yingiz uchun juda kam. Sog'lom minimum: ${b.healthyMin} kg` : "";
}

export function targetNote(b: Body | null, goal: Goal | null, target: number, heightCm: number): string {
  if (!b || !Number.isFinite(target)) return "";
  const tBmi = target / (heightCm / 100) ** 2;
  if (goal === "gain" && tBmi >= 30) return "⚠️ Bu vazn semizlik darajasiga kiradi — kamroq maqsad tanlang.";
  if (goal === "lose" && b.category.startsWith("obese") && target < (b.suggestedTarget ?? 0) - 1) {
    return "💡 Katta maqsad — yaxshi. Lekin avval birinchi bosqichga (−10%) yeting, keyin davom etasiz.";
  }
  return "";
}
