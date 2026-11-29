import { useCallback, useEffect, useRef, useState } from "react";
import { IconBarcode, IconBolt, IconCamera, IconChevron, IconFlip, IconImage, IconPencil } from "./components";
import { detectInFile, getDetector, isProductCode, type Detector } from "./scanner";
import { haptic, tg } from "./telegram";

/** Kamera brauzerda/Telegram'da ishlaydimi (HTTPS + getUserMedia) */
export const cameraSupported = () =>
  typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia && window.isSecureContext;

export type CameraMode = "photo" | "barcode";
type Facing = "environment" | "user";

const SCAN_EVERY_MS = 180;

/** "Ovqat qo'shish": ilova ichidagi to'liq ekranli kamera.
 *  - "Rasm orqali": ovqatni rasmga olish (AI taniydi)
 *  - "Shtrix kod": qadoqdagi kodni avtomatik o'qish (kaloriya va BJU bazadan)
 *  - label: shtrix kod topilmaganda — mahsulot yorlig'ini rasmga olish rejimi
 *  Kameraga ruxsat bo'lmasa — xabar chiqadi, Galereya va Yozish baribir ishlaydi. */
export function CameraView({ initialMode = "photo", label, onCapture, onBarcode, onGallery, onWrite, onClose, onError }: {
  initialMode?: CameraMode;
  label?: boolean;
  onCapture: (file: File) => void;
  /** frame — skanerlash paytidagi kadr (bazada yo'q mahsulotni AI rasmdan tanishi uchun) */
  onBarcode: (code: string, frame?: Blob) => void;
  onGallery: () => void;
  onWrite: () => void;
  onClose: () => void;
  onError: (msg: string) => void;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const [mode, setMode] = useState<CameraMode>(label ? "photo" : initialMode);
  const [facing, setFacing] = useState<Facing>("environment");
  const [ready, setReady] = useState(false);
  const [flash, setFlash] = useState(false);
  const [denied, setDenied] = useState(false);
  const [torch, setTorch] = useState(false);
  const [torchSupported, setTorchSupported] = useState(false);
  const [scanner, setScanner] = useState<"idle" | "loading" | "ready" | "failed">("idle");
  const [manual, setManual] = useState(false);
  const [hidden, setHidden] = useState(() => document.visibilityState === "hidden");
  const found = useRef(false);

  // Maxfiylik: ilova orqa fonga o'tsa / ekran qulflansa — kamera darhol o'chadi, qaytganda qayta yoqiladi
  useEffect(() => {
    const onVis = () => setHidden(document.visibilityState === "hidden");
    document.addEventListener("visibilitychange", onVis);
    window.addEventListener("pagehide", onVis);
    return () => {
      document.removeEventListener("visibilitychange", onVis);
      window.removeEventListener("pagehide", onVis);
    };
  }, []);

  // Kamerani ochish (old/orqa almashganda yoki ilovaga qaytilganda qayta ochiladi)
  useEffect(() => {
    let cancelled = false;
    setReady(false);
    setTorch(false);
    if (hidden) return;
    navigator.mediaDevices
      .getUserMedia({ audio: false, video: { facingMode: { ideal: facing }, width: { ideal: 1920 }, height: { ideal: 1440 } } })
      .then((stream) => {
        if (cancelled) { stream.getTracks().forEach((t) => t.stop()); return; }
        streamRef.current = stream;
        const track = stream.getVideoTracks()[0];
        const caps = (track?.getCapabilities?.() ?? {}) as { torch?: boolean };
        setTorchSupported(!!caps.torch);
        const v = videoRef.current;
        if (v) {
          v.srcObject = stream;
          v.play().catch(() => undefined);
        }
      })
      .catch(() => { if (!cancelled) setDenied(true); });
    return () => {
      cancelled = true;
      streamRef.current?.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
      const v = videoRef.current;
      if (v) v.srcObject = null;  // kadr xotirada qolmasin
    };
  }, [facing, hidden]);

  // Telegram'ning "Orqaga" tugmasi kamerani yopadi
  useEffect(() => {
    const bb = tg?.BackButton;
    if (!bb) return;
    bb.show();
    bb.onClick(onClose);
    return () => { bb.offClick(onClose); bb.hide(); };
  }, [onClose]);

  const gotCode = useCallback((code: string, frame?: Blob) => {
    if (found.current) return;
    found.current = true;
    haptic.success();
    onBarcode(code, frame);
  }, [onBarcode]);

  /** Hozirgi kadr JPEG ko'rinishida (qadoq rasmi) */
  const grabFrame = useCallback(() => new Promise<Blob | undefined>((resolve) => {
    const v = videoRef.current;
    if (!v || !v.videoWidth) return resolve(undefined);
    const scale = Math.min(1, 1600 / Math.max(v.videoWidth, v.videoHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(v.videoWidth * scale);
    canvas.height = Math.round(v.videoHeight * scale);
    canvas.getContext("2d")!.drawImage(v, 0, 0, canvas.width, canvas.height);
    canvas.toBlob((b) => resolve(b ?? undefined), "image/jpeg", 0.88);
  }), []);

  // Shtrix kod rejimi: kadrlarni avtomatik tekshirib turish
  useEffect(() => {
    if (mode !== "barcode" || !ready || manual) return;
    let stop = false;
    let detector: Detector | null = null;
    let timer: number | undefined;
    setScanner((s) => (s === "ready" ? s : "loading"));

    const tick = async () => {
      if (stop) return;
      const v = videoRef.current;
      if (detector && v && v.readyState >= 2) {
        try {
          const codes = await detector.detect(v);
          const code = codes.map((c) => c.rawValue).find(isProductCode);
          if (code && !stop) { gotCode(code, await grabFrame()); return; }
        } catch { /* kadr tayyor emas — keyingisi */ }
      }
      timer = window.setTimeout(tick, SCAN_EVERY_MS);
    };
    getDetector()
      .then((d) => { if (!stop) { detector = d; setScanner("ready"); tick(); } })
      .catch(() => { if (!stop) setScanner("failed"); });
    return () => { stop = true; window.clearTimeout(timer); };
  }, [mode, ready, manual, gotCode, grabFrame]);

  async function toggleTorch() {
    const track = streamRef.current?.getVideoTracks()[0];
    if (!track || !torchSupported) return;
    haptic.tap();
    try {
      await track.applyConstraints({ advanced: [{ torch: !torch } as MediaTrackConstraintSet] });
      setTorch(!torch);
    } catch {
      setTorchSupported(false);
    }
  }

  function switchMode(m: CameraMode) {
    if (m === mode) return;
    haptic.tap();
    found.current = false;
    setManual(false);
    setMode(m);
  }

  function shoot() {
    const v = videoRef.current;
    if (!v || !v.videoWidth) return;
    haptic.tap();
    setFlash(true);
    setTimeout(() => setFlash(false), 180);
    const canvas = document.createElement("canvas");
    canvas.width = v.videoWidth;
    canvas.height = v.videoHeight;
    canvas.getContext("2d")!.drawImage(v, 0, 0);
    canvas.toBlob((blob) => {
      if (blob) onCapture(new File([blob], `ovqat-${Date.now()}.jpg`, { type: "image/jpeg" }));
    }, "image/jpeg", 0.9);
  }

  // Shtrix kod rejimida Galereya — rasmdagi kodni o'qiydi
  function gallery() {
    haptic.tap();
    if (mode === "barcode") fileRef.current?.click();
    else onGallery();
  }
  async function onFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    try {
      const code = await detectInFile(file);
      if (code) gotCode(code, file);
      else { haptic.error(); onError("Rasmda shtrix kod topilmadi"); }
    } catch {
      haptic.error();
      onError("Shtrix kodni o'qib bo'lmadi");
    }
  }

  const isBarcode = mode === "barcode";
  const title = label ? "Yorliqni rasmga oling" : "Ovqatni skanerlash";
  const hint = label
    ? "Ozuqaviy qiymat jadvali to'liq ko'rinsin"
    : isBarcode
      ? scanner === "failed" ? "Skaner yuklanmadi — kodni qo'lda kiriting" : "Shtrix kodni ramka ichiga to'g'rilang"
      : "Ovqatni to'liq va ravshan ko'rsating";

  return (
    <div className="camera" role="dialog" aria-label="Kamera">
      <video
        ref={videoRef} className={`camera-video ${ready ? "on" : ""} ${facing === "user" ? "mirror" : ""}`}
        playsInline muted autoPlay onLoadedData={() => setReady(true)}
      />
      {!ready && (
        <div className="camera-wait">
          {denied ? (
            <>
              <b>Kameraga ruxsat berilmadi</b>
              <span>Telegram sozlamalarida kameraga ruxsat bering yoki pastdagi «Galereya» orqali rasm tanlang.</span>
            </>
          ) : "Kamera ochilmoqda…"}
        </div>
      )}
      {flash && <div className="camera-flash" />}

      <div className="camera-top">
        <div className="camera-bar">
          <button className="camera-round" onClick={() => { haptic.tap(); onClose(); }} aria-label="Orqaga">
            <IconChevron dir="left" />
          </button>
          <span className="camera-title">{title}</span>
          <div className="camera-actions">
            <button className={`camera-round ${torch ? "on" : ""}`} onClick={toggleTorch} disabled={!torchSupported}
              aria-label="Chiroq" aria-pressed={torch} title={torchSupported ? "Chiroq" : "Bu qurilmada chiroqni yoqib bo'lmaydi"}>
              <IconBolt />
            </button>
            <button className="camera-round" aria-label="Kamerani almashtirish"
              onClick={() => { haptic.tap(); setFacing((f) => (f === "environment" ? "user" : "environment")); }}>
              <IconFlip />
            </button>
          </div>
        </div>
        {!label && (
          <div className="camera-modes" role="tablist">
            <button role="tab" aria-selected={!isBarcode} className={!isBarcode ? "on" : ""} onClick={() => switchMode("photo")}>
              <IconCamera /> Rasm orqali
            </button>
            <button role="tab" aria-selected={isBarcode} className={isBarcode ? "on" : ""} onClick={() => switchMode("barcode")}>
              <IconBarcode /> Shtrix kod
            </button>
          </div>
        )}
      </div>

      <div className={`camera-frame ${isBarcode ? "barcode" : ""}`} aria-hidden>
        <i /><i /><i /><i />
        {isBarcode && scanner === "ready" && !manual && <span className="camera-scanline" />}
      </div>

      <p className="camera-hint">
        {isBarcode ? <IconBarcode /> : <IconCamera />}
        <span>{hint}</span>
      </p>

      {manual && <ManualCode onSubmit={gotCode} onCancel={() => setManual(false)} />}

      <div className="camera-bottom">
        {!label && !isBarcode && (
          <button className="camera-bubble" onClick={() => switchMode("barcode")}>
            <IconBarcode /> Shtrix kod
          </button>
        )}
        <button className="camera-side" onClick={gallery}>
          <span className="camera-side-icon"><IconImage /></span>
          <span>Galereya</span>
        </button>
        {isBarcode ? (
          <button className="camera-shutter code" onClick={() => { haptic.tap(); setManual(true); }} aria-label="Kodni qo'lda kiritish">
            <span>123</span>
          </button>
        ) : (
          <button className="camera-shutter" onClick={shoot} disabled={!ready} aria-label="Rasmga olish">
            <span />
          </button>
        )}
        <button className="camera-side" onClick={() => { haptic.tap(); onWrite(); }}>
          <span className="camera-side-icon"><IconPencil /></span>
          <span>Yozish</span>
        </button>
      </div>
      <input ref={fileRef} type="file" accept="image/*" hidden onChange={onFile} />
    </div>
  );
}

/** Kod o'qilmasa (yirtilgan, xira) — raqamlarni qo'lda yozish */
function ManualCode({ onSubmit, onCancel }: { onSubmit: (code: string) => void; onCancel: () => void }) {
  const [value, setValue] = useState("");
  const ok = isProductCode(value);
  return (
    <div className="camera-manual">
      <b>Shtrix kod raqamlari</b>
      <input inputMode="numeric" autoFocus maxLength={14} value={value} placeholder="4780000000000"
        onChange={(e) => setValue(e.target.value.replace(/\D/g, ""))}
        onKeyDown={(e) => { if (e.key === "Enter" && ok) onSubmit(value); }} />
      <div className="camera-manual-actions">
        <button className="btn secondary" onClick={onCancel}>Bekor</button>
        <button className="btn" disabled={!ok} onClick={() => onSubmit(value)}>Qidirish</button>
      </div>
    </div>
  );
}
