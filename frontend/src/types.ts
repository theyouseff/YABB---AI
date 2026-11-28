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
  activity: Activity | null;
}

export type Sex = "male" | "female";
export type Goal = "lose" | "maintain" | "gain";
export type Pace = "slow" | "normal" | "fast";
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

export interface RecognizeResult {
  is_food: boolean;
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
}

export interface ChatMessage {
  id: number;
  role: "user" | "assistant";
  content: string;
  created_at: string;
}
