import { useEffect, useRef, useState } from "react";
import { IconClose, IconImage, IconSwitchCamera } from "./components";
import { haptic, tg } from "./telegram";

/** Kamera brauzerda/Telegram'da ishlaydimi (HTTPS + getUserMedia) */
export const cameraSupported = () =>
  typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia && window.isSecureContext;

/** "Ovqat qo'shish": ilova ichidagi to'liq ekranli kamera — pastda Galereya tugmasi.
 *  Kameraga ruxsat bo'lmasa — xabar chiqadi, Galereya tugmasi baribir ishlaydi. */
export function CameraView({ onCapture, onGallery, onClose }: {
  onCapture: (file: File) => void;
  onGallery: () => void;
  onClose: () => void;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const [facing, setFacing] = useState<"environment" | "user">("environment");
  const [ready, setReady] = useState(false);
  const [flash, setFlash] = useState(false);
  const [canSwitch, setCanSwitch] = useState(false);
  const [denied, setDenied] = useState(false);

  // Kamerani ochish (old/orqa almashganda qayta ochiladi)
  useEffect(() => {
    let cancelled = false;
    setReady(false);
    navigator.mediaDevices
      .getUserMedia({ audio: false, video: { facingMode: { ideal: facing }, width: { ideal: 1920 }, height: { ideal: 1440 } } })
      .then((stream) => {
        if (cancelled) { stream.getTracks().forEach((t) => t.stop()); return; }
        streamRef.current = stream;
        const v = videoRef.current;
        if (v) {
          v.srcObject = stream;
          v.play().catch(() => undefined);
        }
        navigator.mediaDevices.enumerateDevices()
          .then((d) => setCanSwitch(d.filter((x) => x.kind === "videoinput").length > 1))
          .catch(() => undefined);
      })
      .catch(() => { if (!cancelled) setDenied(true); });
    return () => {
      cancelled = true;
      streamRef.current?.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    };
  }, [facing]); // eslint-disable-line react-hooks/exhaustive-deps

  // Telegram'ning "Orqaga" tugmasi kamerani yopadi
  useEffect(() => {
    const bb = tg?.BackButton;
    if (!bb) return;
    bb.show();
    bb.onClick(onClose);
    return () => { bb.offClick(onClose); bb.hide(); };
  }, [onClose]);

  function shoot() {
    const v = videoRef.current;
    if (!v || !v.videoWidth) return;
    haptic.tap();
    setFlash(true);
    setTimeout(() => setFlash(false), 180);
    const canvas = document.createElement("canvas");
    canvas.width = v.videoWidth;
    canvas.height = v.videoHeight;
    const ctx = canvas.getContext("2d")!;
    if (facing === "user") { ctx.translate(canvas.width, 0); ctx.scale(-1, 1); } // old kamera — oynadagidek
    ctx.drawImage(v, 0, 0);
    canvas.toBlob((blob) => {
      if (blob) onCapture(new File([blob], `ovqat-${Date.now()}.jpg`, { type: "image/jpeg" }));
    }, "image/jpeg", 0.9);
  }

  return (
    <div className="camera" role="dialog" aria-label="Kamera">
      <video
        ref={videoRef} className={`camera-video ${facing === "user" ? "mirror" : ""} ${ready ? "on" : ""}`}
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
        <button className="camera-round" onClick={() => { haptic.tap(); onClose(); }} aria-label="Yopish"><IconClose /></button>
        <span className="camera-title">Ovqatni rasmga oling</span>
        <span className="camera-round ghost" aria-hidden />
      </div>

      <div className="camera-frame" aria-hidden>
        <i /><i /><i /><i />
      </div>
      <p className="camera-hint">Ovqat to'liq va yorug' ko'rinsin</p>

      <div className="camera-bottom">
        <button className="camera-side" onClick={() => { haptic.tap(); onGallery(); }}>
          <span className="camera-side-icon"><IconImage /></span>
          <span>Galereya</span>
        </button>
        <button className="camera-shutter" onClick={shoot} disabled={!ready} aria-label="Rasmga olish">
          <span />
        </button>
        <button
          className="camera-side" disabled={!canSwitch}
          onClick={() => { haptic.tap(); setFacing((f) => (f === "environment" ? "user" : "environment")); }}
        >
          <span className="camera-side-icon"><IconSwitchCamera /></span>
          <span>Aylantirish</span>
        </button>
      </div>
    </div>
  );
}
