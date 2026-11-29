export interface Me {
  id: number;
  first_name: string;
  username: string | null;
  language: string;
  timezone: string;
  daily_kcal_goal: number;
  protein_goal: number | null;
  fat_goal: number | null;
  carbs_goal: number | null;
  last_name: string | null;
  onboarded: boolean;
  sex: Sex | null;
  age: number | null;
  height_cm: number | null;
  weight_kg: number | null;
  goal: Goal | null;
  target_weight_kg: number | null;
  pace: Pace | null;
  gain_type?: GainType | null;
  activity: Activity | null;
  /** Kun yakuni hisoboti (botda har kuni 21:30) */
  summary_enabled: boolean;
  /** Moslashuvchan TDEE: me'yor haqiqiy natijaga (ovqat + vazn tarixi) moslashadi */
  adaptive_enabled: boolean;
  /** Kunlik suv me'yori, ml */
  water_goal_ml: number;
  /** Suv ichish eslatmasi botda (09:00–21:00, me'yordan orqada qolsa) */
  water_reminder: boolean;
}

export type MeUpdate = Partial<Pick<Me, "daily_kcal_goal" | "protein_goal" | "fat_goal" | "carbs_goal" | "summary_enabled" | "water_reminder">>;

export type Sex = "male" | "female";
export type Goal = "lose" | "maintain" | "gain";
export type Pace = "slow" | "normal" | "fast";
/** Vazn olishda: mushak massasi (zalda) yoki umumiy vazn (juda ozg'inlar uchun) */
export type GainType = "muscle" | "mass";
export type Activity = "low" | "medium" | "high";

export interface ProfileIn {
  first_name: string;
  last_name: string;
  sex: Sex;
  age: number;
  height_cm: number;
  weight_kg: number;
  goal: Goal;
  target_weight_kg: number | null;
  pace: Pace;
  gain_type: GainType;
  activity: Activity;
}

export interface Plan {
  bmr: number;
  tdee: number;
  daily_kcal: number;
  protein_g: number;
  fat_g: number;
  carbs_g: number;
  kg_per_week: number;
  weeks_to_target: number | null;
  limited_by_minimum: boolean;
  /** Ozish/semirish: uchala tezlik varianti (anketadagi "Qanday tezlikda?" qadami) */
  options?: PaceOption[];
}

export interface PaceOption {
  pace: Pace;
  daily_kcal: number;
  kg_per_week: number;
  weeks_to_target: number | null;
  limited: boolean;
}

export interface Totals {
  kcal: number;
  protein: number;
  fat: number;
  carbs: number;
}

export interface Meal extends Totals {
  id: number;
  name: string;
  grams: number;
  kcal_100g: number;
  protein_100g: number;
  fat_100g: number;
  carbs_100g: number;
  source: "ai" | "manual" | "plan";
  ai_provider: string | null;
  eaten_at: string;
  photo_url: string | null;
}

export interface Day {
  date: string;
  totals: Totals;
  goal_kcal: number;
  meals: Meal[];
}

export interface WeekDay {
  date: string;
  totals: Totals;
  meals_count: number;
}

export interface Week {
  goal_kcal: number;
  days: WeekDay[];
  average_kcal: number;
}

export interface RecognizedItem {
  name: string;
  name_en: string | null;
  confidence: number;
  kcal_100g: number;
  protein_100g: number;
  fat_100g: number;
  carbs_100g: number;
  suggested_grams: number;
  /** Ma'lumotnoma jadvalidagi taom turi va AI ning xom taxmini (shaxsiy moslashtirish uchun) */
  ref?: string | null;
  ai_grams?: number | null;
  /** Taxmin foydalanuvchining odatiy porsiyasiga moslandi */
  calibrated?: boolean;
}

export interface MealCreate {
  name: string;
  grams: number;
  kcal_100g: number;
  protein_100g: number;
  fat_100g: number;
  carbs_100g: number;
  source?: "ai" | "manual" | "barcode";
  ai_provider?: string | null;
  photo?: string | null;
  ref?: string | null;
  ai_grams?: number | null;
}

/** Shtrix kod bo'yicha mahsulot (qiymatlar 100 g uchun) */
export interface BarcodeProduct {
  code: string;
  name: string;
  brand: string | null;
  kcal_100g: number;
  protein_100g: number;
  fat_100g: number;
  carbs_100g: number;
  package_g: number | null;
  serving_g: number | null;
  image_url: string | null;
  /** off — Open Food Facts; label — yorliqdan o'qilgan; web — AI internetdan topgan; guess — AI taxmini */
  source: "off" | "label" | "web" | "guess";
  suggested_grams: number;
}

export interface RecognizeResult {
  is_food: boolean;
  items: RecognizedItem[];
  /** Saqlangan rasm (auto_save=false) — tasdiqlab saqlashda MealCreate.photo ga beriladi */
  photo?: string | null;
  saved_meals: Meal[];
  today_totals: Totals;
  goal_kcal: number;
  provider: string;
  remaining_today: number;
}

export interface PlanItem {
  name: string;
  grams: number;
  kcal: number;
  p: number;
  f: number;
  c: number;
}

export interface PlanMeal {
  index: number;
  type: "breakfast" | "lunch" | "dinner" | "snack";
  label: string;
  title: string;
  time: string;
  note: string;
  items: PlanItem[];
  steps: string[];
  image_url: string | null;
  image_credit: string | null;
  image_pending: boolean;
  kcal: number;
  protein: number;
  fat: number;
  carbs: number;
  eaten: boolean;
  /** Taomning barqaror kaliti (sevimlilar/retseptlar bilan bog'lanadi) */
  key: string;
  favorite_id: number | null;
}

export interface DayPlan {
  date: string;
  target_kcal: number;
  total_kcal: number;
  total_protein: number;
  total_fat: number;
  total_carbs: number;
  meals: PlanMeal[];
  tips: string[];
  variants_left: number;
  provider: string | null;
  /** "O'zimdagi mahsulotlardan" tuzilgan bo'lsa — foydalanuvchi yozgan ro'yxat */
  products?: string | null;
}

export interface ChatMessage {
  id: number;
  role: "user" | "assistant";
  content: string;
  created_at: string;
}

/* ---------- Suv ---------- */
export interface Water {
  date: string;
  ml: number;
  goal_ml: number;
}

/* ---------- Vazn ---------- */
export interface WeightEntry {
  date: string;
  kg: number;
}

export interface Weight {
  current_kg: number | null;
  start_kg: number | null;
  target_kg: number | null;
  entries: WeightEntry[];
}

export interface WeightSaved {
  me: Me;
  weight: Weight;
}

/** Moslashuvchan TDEE holati */
export interface Adaptive {
  enabled: boolean;
  /** Haqiqiy sarf hisoblangan va me'yorda ishlatilyapti */
  ready: boolean;
  formula_tdee: number | null;
  tdee: number | null;
  observed_tdee: number | null;
  /** Haqiqiy natija ulushi 0..1 */
  weight: number;
  daily_kcal: number;
  avg_intake: number | null;
  kg_per_week: number | null;
  logged_days: number;
  weighins: number;
  span_days: number;
  need_logged_days: number;
  need_weighins: number;
  need_span_days: number;
}

/* ---------- Sevimlilar va retseptlar ---------- */
export interface Dish {
  key: string;
  title: string;
  type: PlanMeal["type"];
  label: string;
  kcal: number;
  protein: number;
  fat: number;
  carbs: number;
  items: PlanItem[];
  steps: string[];
  note: string;
  image_url: string | null;
  image_credit: string | null;
  favorite_id: number | null;
  last_date: string | null;
}

export type FavoriteIn = { plan_index: number } | { recipe_key: string };

export interface DishEaten {
  added: Meal[];
  day: Day;
}
