import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";
import { IconCamera, IconChart, IconChat, IconPlan, IconSettings, IconToday, Toast, useToast } from "./components";
import { compressImage } from "./image";
import Onboarding from "./Onboarding";
import { forgetPlan, PlanPage, prefetchPlan } from "./PlanPage";
import { TrainerPage } from "./TrainerPage";
import { HistoryPage, SettingsPage, TodayPage } from "./pages";
import { AnalyzeSheet, EditMealSheet, type AnalyzeState } from "./sheets";
import { haptic, insideTelegram } from "./telegram";
import type { Day, Me, Meal } from "./types";

type Tab = "today" | "plan" | "trainer" | "history" | "settings";

export default function App() {
  const [tab, setTab] = useState<Tab>("today");
  const [me, setMe] = useState<Me | null>(null);
  const [day, setDay] = useState<Day | null>(null);
  const [fatal, setFatal] = useState<string | null>(null);
  const [analyze, setAnalyze] = useState<AnalyzeState | null>(null);
  const [editing, setEditing] = useState<Meal | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const [editProfile, setEditProfile] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const toast = useToast();

  const reloadDay = useCallback(() => {
    api.day().then(setDay).catch(() => undefined);
    setRefreshKey((k) => k + 1);
  }, []);

  useEffect(() => {
    Promise.all([api.me(), api.day()])
      .then(([m, d]) => {
        setMe(m);
        setDay(d);
        if (m.onboarded) prefetchPlan().catch(() => undefined); // Ratsion bo'limi kirishi bilan tayyor tursin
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

  const pickPhoto = () => {
    haptic.tap();
    fileRef.current?.click();
  };

  async function onFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    const preview = URL.createObjectURL(file);
    setAnalyze({ stage: "loading", preview });
    try {
      const result = await api.recognize(await compressImage(file));
      setAnalyze({ stage: "done", preview, result });
      if (result.saved_meals.length) haptic.success();
      reloadDay();
    } catch (err) {
      haptic.error();
      setAnalyze({ stage: "error", preview, message: err instanceof ApiError ? err.message : "Xatolik yuz berdi" });
    }
  }

  const closeAnalyze = useCallback(() => {
    setAnalyze((a) => { if (a) URL.revokeObjectURL(a.preview); return null; });
  }, []);
  const closeEdit = useCallback(() => setEditing(null), []);

  // Natija oynasidagi ovqatni tahrirlaganda u yerda ham yangilansin
  const patchAnalyze = (fn: (meals: Meal[]) => Meal[]) =>
    setAnalyze((a) => (a?.stage === "done" ? { ...a, result: { ...a.result, saved_meals: fn(a.result.saved_meals) } } : a));

  if (fatal) {
    return (
      <div className="app">
        <div className="card empty" style={{ marginTop: 40 }}>
          <div className="icon-circle"><IconSettings /></div>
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
    <div className={`app ${tab === "today" ? "has-fab" : ""}`}>
      {!me ? (
        <TodayPage me={{} as Me} day={null} onEdit={() => undefined} />
      ) : tab === "today" ? (
        <TodayPage me={me} day={day} onEdit={setEditing} />
      ) : tab === "plan" ? (
        <PlanPage
          onEaten={(kcal) => { reloadDay(); toast.show({ text: `+${Math.round(kcal)} kkal qo'shildi` }); }}
          onError={(text) => toast.show({ text, error: true })}
        />
      ) : tab === "trainer" ? (
        <TrainerPage name={me.first_name} />
      ) : tab === "history" ? (
        <HistoryPage me={me} refreshKey={refreshKey} />
      ) : (
        <SettingsPage
          me={me}
          onEditProfile={() => setEditProfile(true)}
          onSaved={(m) => { setMe(m); reloadDay(); toast.show({ text: "Saqlandi" }); }}
          onError={(text) => toast.show({ text, error: true })}
        />
      )}

      <input ref={fileRef} type="file" accept="image/*" hidden onChange={onFile} />

      {tab === "today" && me && (
        <button className="fab" onClick={pickPhoto}>
          <IconCamera /> Ovqatni rasmga olish
        </button>
      )}

      <nav className="tabbar">
        <div className="tabbar-inner">
          {([
            ["today", "Bugun", <IconToday key="i" />],
            ["plan", "Ratsion", <IconPlan key="i" />],
            ["trainer", "Trener", <IconChat key="i" />],
            ["history", "Tarix", <IconChart key="i" />],
            ["settings", "Profil", <IconSettings key="i" />],
          ] as const).map(([id, label, icon]) => (
            <button key={id} className={`tab ${tab === id ? "active" : ""}`} onClick={() => { haptic.tap(); setTab(id); }}>
              {icon}
              {label}
            </button>
          ))}
        </div>
      </nav>

      {analyze && !editing && (
        <AnalyzeSheet
          state={analyze}
          onClose={closeAnalyze}
          onEdit={setEditing}
          onRetry={() => { closeAnalyze(); pickPhoto(); }}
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
