import { useEffect, useState } from "react";
import { api, ApiError } from "./api";
import { MealRow, Sheet } from "./components";
import { n0 } from "./format";
import { confirmDialog, haptic } from "./telegram";
import type { Meal, RecognizeResult } from "./types";

/* ---------- Rasm tahlili: jarayon va natija ---------- */
export type AnalyzeState =
  | { stage: "loading"; preview: string }
  | { stage: "done"; preview: string; result: RecognizeResult }
  | { stage: "error"; preview: string; message: string };

/* Tahlil kutilayotganda bosqichlar navbat bilan ko'rsatiladi (oxirgisida to'xtaydi) */
const PHASES = ["Rasm o'qilmoqda…", "Ovqat aniqlanmoqda…", "Kaloriya hisoblanmoqda…"];

function AnalyzingPhase() {
  const [i, setI] = useState(0);
  useEffect(() => {
    if (i >= PHASES.length - 1) return;
    const t = setTimeout(() => setI(i + 1), 2500);
    return () => clearTimeout(t);
  }, [i]);
  return <p className="hint pulse">{PHASES[i]}</p>;
}

export function AnalyzeSheet({
  state, onClose, onEdit, onRetry,
}: {
  state: AnalyzeState;
  onClose: () => void;
  onEdit: (m: Meal) => void;
  onRetry: () => void;
}) {
  return (
    <Sheet onClose={onClose}>
      {state.stage === "loading" && (
        <div className="analyzing">
          <img src={state.preview} alt="" />
          <p className="analyzing-title">Ovqat tahlil qilinmoqda…</p>
          <AnalyzingPhase />
          <p className="hint">Odatda 3–8 soniya</p>
        </div>
      )}

      {state.stage === "error" && (
        <div className="analyzing">
          <img src={state.preview} alt="" className="dim" />
          <p className="analyzing-title">{state.message}</p>
          <div className="analyzing-actions">
            <button className="btn" onClick={onRetry}>Boshqa rasm tanlash</button>
            <button className="btn secondary" onClick={onClose}>Yopish</button>
          </div>
        </div>
      )}

      {state.stage === "done" && (() => {
        const { result } = state;
        if (!result.is_food || result.saved_meals.length === 0) {
          return (
            <div className="analyzing">
              <img src={state.preview} alt="" className="dim" />
              <p className="analyzing-title">Rasmda ovqat topilmadi</p>
              <p className="hint">Ovqatni yaqinroqdan, yorug' joyda rasmga olib ko'ring.</p>
              <div className="analyzing-actions">
                <button className="btn" onClick={onRetry}>Qayta urinish</button>
              </div>
            </div>
          );
        }
        const added = result.saved_meals.reduce((s, m) => s + m.kcal, 0);
        return (
          <>
            <h2>Qo'shildi</h2>
            <p className="hint" style={{ margin: "0 0 8px" }}>Gramm noto'g'ri bo'lsa — ovqatni bosib tuzating</p>
            {result.saved_meals.map((m) => (
              <MealRow key={m.id} meal={m} onClick={() => onEdit(m)} />
            ))}
            <div className="result-total">
              <span>+{n0(added)} kkal</span>
              <span>
                Bugun: <b>{n0(result.today_totals.kcal)}</b> / {n0(result.goal_kcal)}
              </span>
            </div>
            <button className="btn" onClick={onClose}>Tayyor</button>
            {result.remaining_today <= 5 && (
              <p className="hint" style={{ textAlign: "center" }}>
                Bugun yana {result.remaining_today} ta rasm tahlil qilish mumkin
              </p>
            )}
          </>
        );
      })()}
    </Sheet>
  );
}

/* ---------- Grammni tuzatish / o'chirish ---------- */
export function EditMealSheet({
  meal, onClose, onSaved, onDeleted, onError,
}: {
  meal: Meal;
  onClose: () => void;
  onSaved: (m: Meal) => void;
  onDeleted: (id: number) => void;
  onError: (msg: string) => void;
}) {
  const [grams, setGrams] = useState(String(Math.round(meal.grams)));
  const [busy, setBusy] = useState(false);
  const g = Number(grams.replace(",", "."));
  const valid = Number.isFinite(g) && g >= 1 && g <= 5000;
  const kcal = valid ? (meal.kcal_100g * g) / 100 : 0;

  const set = (v: number) => {
    haptic.tap();
    setGrams(String(Math.max(1, Math.min(5000, Math.round(v)))));
  };

  async function save() {
    if (!valid) return;
    setBusy(true);
    try {
      const updated = await api.updateMeal(meal.id, { grams: g });
      haptic.success();
      onSaved(updated);
    } catch (e) {
      haptic.error();
      onError(e instanceof ApiError ? e.message : "Saqlab bo'lmadi");
      setBusy(false);
    }
  }

  async function remove() {
    if (!(await confirmDialog(`"${meal.name}" o'chirilsinmi?`))) return;
    setBusy(true);
    try {
      await api.deleteMeal(meal.id);
      haptic.success();
      onDeleted(meal.id);
    } catch (e) {
      onError(e instanceof ApiError ? e.message : "O'chirib bo'lmadi");
      setBusy(false);
    }
  }

  return (
    <Sheet onClose={onClose}>
      <h2>{meal.name}</h2>
      <p className="hint" style={{ margin: 0 }}>100 g da {n0(meal.kcal_100g)} kkal</p>

      <div className="grams-input">
        <button className="step" onClick={() => set((valid ? g : meal.grams) - 10)}>−</button>
        <input
          inputMode="decimal" value={grams} aria-label="Gramm"
          onChange={(e) => setGrams(e.target.value.replace(/[^\d.,]/g, ""))}
        />
        <button className="step" onClick={() => set((valid ? g : meal.grams) + 10)}>+</button>
      </div>
      <div className="chips">
        {[0.5, 1, 1.5, 2].map((k) => (
          <button key={k} className={`chip ${valid && Math.round(meal.grams * k) === g ? "on" : ""}`}
            onClick={() => set(meal.grams * k)}>
            {k === 1 ? "AI taxmini" : `×${k}`} · {n0(meal.grams * k)} g
          </button>
        ))}
      </div>
      <div className="preview-kcal">
        {valid ? <>= <b>{n0(kcal)} kkal</b></> : "1 dan 5000 gacha son kiriting"}
      </div>

      <button className="btn" disabled={!valid || busy} onClick={save}>Saqlash</button>
      <button className="btn danger" disabled={busy} onClick={remove}>O'chirish</button>
    </Sheet>
  );
}
