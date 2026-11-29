import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";
import { IconChart, IconChat, IconHome, IconPlan, IconGear, IconUser, Toast, useToast } from "./components";
import { compressImage } from "./image";
import Onboarding from "./Onboarding";
import { forgetPlan, PlanPage, prefetchPlan } from "./PlanPage";
import { TrainerPage } from "./TrainerPage";
import { HistoryPage, ProfilePage, TodayPage } from "./pages";
import { CameraView, cameraSupported, type CameraMode } from "./camera";
import {
  AnalyzeSheet, EditMealSheet, NotificationsSheet, TextFoodSheet, WaterSheet, WeightSheet, type AnalyzeState,
} from "./sheets";
import { haptic, insideTelegram } from "./telegram";
import type { BarcodeProduct, Day, Me, Meal, MealCreate, RecognizeResult, Water } from "./types";

type Tab = "today" | "plan" | "trainer" | "history" | "settings";
type Tool = "notifications" | "water" | "weight";

const noop = () => undefined;
const TODAY_STUB = {
  me: {} as Me, day: null, water: null,
  onEdit: noop, onAddMeal: noop, onOpenPlan: noop, onWater: noop, onWeight: noop, onBell: noop,
};

export default function App() {
  const [tab, setTab] = useState<Tab>("today");
  const [me, setMe] = useState<Me | null>(null);
  const [day, setDay] = useState<Day | null>(null);
  const [fatal, setFatal] = useState<string | null>(null);
  const [analyze, setAnalyze] = useState<AnalyzeState | null>(null);
  const lastPhoto = useRef<Blob | null>(null);  // izoh bilan qayta tahlil uchun
  const [editing, setEditing] = useState<Meal | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const [editProfile, setEditProfile] = useState(false);
  const [water, setWater] = useState<Water | null>(null);
  const [tool, setTool] = useState<Tool | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [cameraMode, setCameraMode] = useState<CameraMode>("photo");
  // Shtrix kod topilmaganda: shu kod uchun yorliq rasmga olinadi (kamera va galereya)
  const [labelCode, setLabelCode] = useState<string | null>(null);
  const labelRef = useRef<string | null>(null);
  labelRef.current = labelCode;
  const [textFood, setTextFood] = useState<string | null>(null);  // "Yozish" oynasi (boshlang'ich matn)
  const toast = useToast();

  const reloadDay = useCallback(() => {
    api.day().then(setDay).catch(() => undefined);
    api.water().then(setWater).catch(() => undefined);
    setRefreshKey((k) => k + 1);
  }, []);

  useEffect(() => {
    Promise.all([api.me(), api.day()])
      .then(([m, d]) => {
        setMe(m);
        setDay(d);
        if (m.onboarded) prefetchPlan().catch(() => undefined); // Ratsion bo'limi kirishi bilan tayyor tursin
        api.water().then(setWater).catch(() => undefined);
      })
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) {
          setFatal(insideTelegram ? "Sessiya eskirdi. Ilovani yopib, qayta oching." : "Ilovani Telegram bot orqali oching.");
        } else {
          setFatal(e instanceof ApiError ? e.message : "Serverga ulanib bo'lmadi");
        }
      });
  }, []);

  // Bo'lim almashganda sahifa yuqoridan ochilsin
  useEffect(() => { window.scrollTo(0, 0); }, [tab]);

  // Telegram'dan qaytilganda (masalan ertasi kuni) ma'lumotni yangilash
  useEffect(() => {
    const onVisible = () => {
      if (document.visibilityState !== "visible" || !me) return;
      reloadDay();
      if (me.onboarded) prefetchPlan().catch(() => undefined);
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, [me, reloadDay]);

  // "Ovqat qo'shish": darhol ilova ichidagi kamera (pastda Galereya); kamera bo'lmasa — oddiy tanlash oynasi
  const openCamera = (mode: CameraMode = "photo", label: string | null = null) => {
    haptic.tap();
    setLabelCode(label);
    setCameraMode(mode);
    if (cameraSupported()) setCameraOpen(true);
    else fileRef.current?.click();
  };
  const pickPhoto = () => openCamera("photo");
  const openGallery = () => {
    setCameraOpen(false);
    fileRef.current?.click();
  };
  const closeCamera = useCallback(() => { setCameraOpen(false); setLabelCode(null); }, []);
  const openWrite = () => {
    setCameraOpen(false);
    setLabelCode(null);
    setTextFood("");
  };
  const closeTextFood = useCallback(() => setTextFood(null), []);

  /** "Yozish": AI matndan kaloriya va BJU ni hisoblab, o'zi saqlaydi */
  async function analyzeText(text: string) {
    setTextFood(null);
    setAnalyze({ stage: "loading", preview: null, text });
    try {
      const result = await api.recognizeText(text);
      setAnalyze({ stage: "done", preview: null, text, result });
      if (result.saved_meals.length) haptic.success();
      reloadDay();
    } catch (err) {
      haptic.error();
      setAnalyze({ stage: "error", preview: null, text, message: err instanceof ApiError ? err.message : "Xatolik yuz berdi" });
    }
  }

  async function onFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    if (labelRef.current) await readLabel(labelRef.current, file);
    else await analyzeFile(file);
  }

  /** Shtrix kod: mahsulot bazadan → "Qancha yedingiz?" (topilmasa — yorliqni rasmga olish taklifi) */
  async function lookupBarcode(code: string, frame?: Blob) {
    setCameraOpen(false);
    setAnalyze({ stage: "loading", preview: null, barcode: code });
    try {
      let p: BarcodeProduct;
      try {
        p = await api.barcode(code);
      } catch (err) {
        if (!(err instanceof ApiError && err.status === 404)) throw err;
        // Bazada yo'q — AI internetdan qidiradi va qadoq rasmidan taniydi
        setAnalyze({ stage: "loading", preview: null, barcode: code, searching: true });
        p = await api.barcodeIdentify(code, frame);
      }
      haptic.tap();
      setAnalyze({ stage: "confirm", preview: p.image_url, barcode: code, result: productResult(p) });
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        haptic.error();
        setAnalyze({ stage: "missing", preview: null, barcode: code });
      } else {
        haptic.error();
        setAnalyze({ stage: "error", preview: null, barcode: code, message: err instanceof ApiError ? err.message : "Xatolik yuz berdi" });
      }
    }
  }

  /** Topilmagan mahsulot yorlig'i: AI qiymatlarni o'qiydi, mahsulot bazaga qo'shiladi */
  async function readLabel(code: string, file: File) {
    setCameraOpen(false);
    setLabelCode(null);
    const preview = URL.createObjectURL(file);
    setAnalyze({ stage: "loading", preview, barcode: code });
    try {
      const p = await api.barcodeLabel(code, await compressImage(file));
      haptic.tap();
      setAnalyze({ stage: "confirm", preview, barcode: code, result: productResult(p) });
    } catch (err) {
      haptic.error();
      setAnalyze({ stage: "error", preview, barcode: code, message: err instanceof ApiError ? err.message : "Xatolik yuz berdi" });
    }
  }

  /** Brend nomda bo'lmasa va qisqa bo'lsa qo'shiladi: "Kefir 2.5% (Lactel)"; "Coca Cola (COCA-COLA SERVICES SA/NV)" emas */
  function withBrand(name: string, brand: string | null) {
    const norm = (v: string) => v.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
    const first = norm((brand ?? "").split(/[\s,]/)[0] ?? "");
    if (!brand || !first || norm(name).includes(first) || brand.length > 24) return name;
    return `${name} (${brand})`;
  }

  function productResult(p: BarcodeProduct): RecognizeResult {
    const grams = p.suggested_grams || 100;
    return {
      is_food: true,
      items: [{
        name: withBrand(p.name, p.brand),
        name_en: null, confidence: p.source === "guess" ? 0.5 : p.source === "web" ? 0.8 : 1,
        kcal_100g: p.kcal_100g, protein_100g: p.protein_100g, fat_100g: p.fat_100g, carbs_100g: p.carbs_100g,
        suggested_grams: grams,
      }],
      photo: null, saved_meals: [], today_totals: day?.totals ?? { kcal: 0, protein: 0, fat: 0, carbs: 0 },
      goal_kcal: me?.daily_kcal_goal ?? 0, provider: p.source, remaining_today: 99,
    };
  }

  async function analyzeFile(file: File) {
    setCameraOpen(false);
    const preview = URL.createObjectURL(file);
    setAnalyze({ stage: "loading", preview });
    lastPhoto.current = null;
    await recognizePhoto(preview, async () => (lastPhoto.current = await compressImage(file)));
  }

  /** "Noto'g'ri aniqlandimi?" — o'sha rasm foydalanuvchi izohi bilan qayta tahlil qilinadi */
  async function reanalyze(hint: string) {
    const photo = lastPhoto.current;
    if (!analyze?.preview || !photo) return;
    const preview = analyze.preview;
    setAnalyze({ stage: "loading", preview, hint });
    await recognizePhoto(preview, async () => photo, hint);
  }

  async function recognizePhoto(preview: string, photo: () => Promise<Blob>, hint?: string) {
    try {
      // Avval faqat tanish: AI grammni taxmin qiladi, foydalanuvchi "Qancha yedingiz?" da tasdiqlaydi
      const result = await api.recognize(await photo(), false, hint);
      if (result.is_food && result.items.length > 0) {
        haptic.tap();
        setAnalyze({ stage: "confirm", preview, result });
      } else {
        setAnalyze({ stage: "done", preview, result });
      }
    } catch (err) {
      haptic.error();
      setAnalyze({ stage: "error", preview, message: err instanceof ApiError ? err.message : "Xatolik yuz berdi" });
    }
  }

  /** "Qancha yedingiz?" — tasdiqlangan grammlar bilan saqlash, keyin "Qo'shildi" oynasi */
  async function confirmMeals(items: MealCreate[]) {
    if (analyze?.stage !== "confirm") return;
    const { preview, result } = analyze;
    try {
      const saved = await api.saveMeals(items);
      const today = await api.day();
      haptic.success();
      setAnalyze({ stage: "done", preview, result: { ...result, saved_meals: saved, today_totals: today.totals } });
      reloadDay();
    } catch (err) {
      haptic.error();
      toast.show({ text: err instanceof ApiError ? err.message : "Saqlab bo'lmadi", error: true });
      throw err;
    }
  }

  const closeAnalyze = useCallback(() => {
    setAnalyze((a) => { if (a?.preview) URL.revokeObjectURL(a.preview); return null; });
  }, []);
  const closeEdit = useCallback(() => setEditing(null), []);
  const closeTool = useCallback(() => setTool(null), []);
  const showError = useCallback((text: string) => toast.show({ text, error: true }), [toast.show]);

  // Natija oynasidagi ovqatni tahrirlaganda u yerda ham yangilansin
  const patchAnalyze = (fn: (meals: Meal[]) => Meal[]) =>
    setAnalyze((a) => (a?.stage === "done" ? { ...a, result: { ...a.result, saved_meals: fn(a.result.saved_meals) } } : a));

  if (fatal) {
    return (
      <div className="app">
        <div className="card empty" style={{ marginTop: 40 }}>
          <div className="icon-circle"><IconGear /></div>
          <p>{fatal}</p>
        </div>
      </div>
    );
  }

  // Birinchi kirish: anketa to'ldirilmaguncha akkaunt ochilmaydi
  if (me && (!me.onboarded || editProfile)) {
    return (
      <>
        <Onboarding
          me={me}
          editing={me.onboarded}
          onCancel={me.onboarded ? () => setEditProfile(false) : undefined}
          onDone={(m) => {
            setMe(m);
            setEditProfile(false);
            forgetPlan(); // me'yor o'zgardi — yangi ratsion fonda tuziladi
            setTimeout(() => prefetchPlan().catch(() => undefined), 1500);
            setTab("today");
            reloadDay();
            toast.show({ text: me.onboarded ? "Profil yangilandi" : `Xush kelibsiz, ${m.first_name}!` });
          }}
        />
        <Toast msg={toast.msg} onDone={toast.clear} />
      </>
    );
  }

  return (
    <div className="app">
      {!me ? (
        <TodayPage {...TODAY_STUB} />
      ) : tab === "today" ? (
        <TodayPage
          me={me}
          day={day}
          water={water}
          onEdit={setEditing}
          onAddMeal={pickPhoto}
          onOpenPlan={() => setTab("plan")}
          onWater={() => setTool("water")}
          onWeight={() => setTool("weight")}
          onBell={() => setTool("notifications")}
        />
      ) : tab === "plan" ? (
        <PlanPage
          onEaten={(kcal) => { reloadDay(); toast.show({ text: `+${Math.round(kcal)} kkal qo'shildi` }); }}
          onError={showError}
        />
      ) : tab === "trainer" ? (
        <TrainerPage />
      ) : tab === "history" ? (
        <HistoryPage me={me} refreshKey={refreshKey} />
      ) : (
        <ProfilePage
          me={me}
          onEditProfile={() => setEditProfile(true)}
          onSaved={(m) => { setMe(m); reloadDay(); toast.show({ text: "Saqlandi" }); }}
          onError={showError}
        />
      )}

      <input ref={fileRef} type="file" accept="image/*" hidden onChange={onFile} />
      {cameraOpen && (
        <CameraView
          key={labelCode ?? cameraMode}
          initialMode={cameraMode}
          label={!!labelCode}
          onCapture={(file) => (labelCode ? readLabel(labelCode, file) : analyzeFile(file))}
          onBarcode={lookupBarcode}
          onGallery={openGallery}
          onWrite={openWrite}
          onClose={closeCamera}
          onError={showError}
        />
      )}
      {textFood !== null && <TextFoodSheet initial={textFood} onClose={closeTextFood} onSubmit={analyzeText} />}

      <nav className="tabbar">
        <div className="tabbar-inner">
          {([
            ["today", "Bugun", <IconHome key="i" filled={tab === "today"} />],
            ["plan", "Ratsion", <IconPlan key="i" />],
            ["trainer", "Trener", <IconChat key="i" />],
            ["history", "Tarix", <IconChart key="i" />],
            ["settings", "Profil", <IconUser key="i" filled={tab === "settings"} />],
          ] as const).map(([id, label, icon]) => (
            <button
              key={id} className={`tab ${tab === id ? "active" : ""}`} aria-current={tab === id ? "page" : undefined}
              onClick={() => { haptic.tap(); setTab(id); }}
            >
              {icon}
              {label}
            </button>
          ))}
        </div>
      </nav>

      {me && tool === "notifications" && (
        <NotificationsSheet me={me} onClose={closeTool} onSaved={setMe} onError={showError} />
      )}
      {me && tool === "water" && (
        <WaterSheet me={me} water={water} fallbackGoal={me.water_goal_ml || 2000} onClose={closeTool} onChange={setWater}
          onMe={setMe} onError={showError} />
      )}
      {me && tool === "weight" && (
        <WeightSheet
          me={me}
          onClose={closeTool}
          onError={showError}
          onSaved={(m) => {
            setMe(m);
            setTool(null);
            reloadDay();
            // me'yor o'zgargan bo'lishi mumkin — ratsion qayta tuzilsin
            if (m.daily_kcal_goal !== me.daily_kcal_goal) {
              forgetPlan();
              setTimeout(() => prefetchPlan().catch(() => undefined), 1500);
            }
            toast.show({ text: "Vazn saqlandi" });
          }}
        />
      )}

      {analyze && !editing && (
        <AnalyzeSheet
          state={analyze}
          onClose={closeAnalyze}
          onEdit={setEditing}
          onConfirm={confirmMeals}
          onReanalyze={reanalyze}
          onLabel={(code) => { closeAnalyze(); openCamera("photo", code); }}
          onPhoto={() => { closeAnalyze(); openCamera("photo"); }}
          onRetry={() => {
            if (analyze.barcode) { closeAnalyze(); openCamera("barcode"); return; }
            const retryText = analyze.preview ? null : analyze.text ?? "";
            closeAnalyze();
            if (retryText === null) pickPhoto();
            else setTextFood(retryText);
          }}
        />
      )}

      {editing && (
        <EditMealSheet
          meal={editing}
          onClose={closeEdit}
          onSaved={(m) => { patchAnalyze((ms) => ms.map((x) => (x.id === m.id ? m : x))); setEditing(null); reloadDay(); toast.show({ text: "Yangilandi" }); }}
          onDeleted={(id) => { patchAnalyze((ms) => ms.filter((x) => x.id !== id)); setEditing(null); reloadDay(); toast.show({ text: "O'chirildi" }); }}
          onError={(text) => toast.show({ text, error: true })}
        />
      )}

      <Toast msg={toast.msg} onDone={toast.clear} />
    </div>
  );
}
