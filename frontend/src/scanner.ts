/** Shtrix kod o'qish: brauzerning o'z BarcodeDetector'i (Android Chrome), bo'lmasa ZXing (WebAssembly, iPhone).
 *  ZXing faqat birinchi marta "Shtrix kod" rejimi ochilganda yuklanadi — ilovaning boshlanishi og'irlashmaydi. */

const FORMATS = ["ean_13", "ean_8", "upc_a", "upc_e", "code_128", "itf"] as const;

type Source = HTMLVideoElement | ImageBitmap | HTMLCanvasElement;
export interface Detector {
  detect: (source: Source) => Promise<{ rawValue: string }[]>;
}

let pending: Promise<Detector> | null = null;

async function nativeDetector(): Promise<Detector | null> {
  const BD = (window as unknown as { BarcodeDetector?: any }).BarcodeDetector;
  if (!BD) return null;
  try {
    const supported: string[] = await BD.getSupportedFormats();
    const formats = FORMATS.filter((f) => supported.includes(f));
    if (!formats.includes("ean_13")) return null;
    return new BD({ formats });
  } catch {
    return null;
  }
}

async function zxingDetector(): Promise<Detector> {
  const [{ BarcodeDetector, prepareZXingModule }, wasm] = await Promise.all([
    import("barcode-detector/ponyfill"),
    import("zxing-wasm/reader/zxing_reader.wasm?url"),
  ]);
  // .wasm fayl ilovaning o'zidan (CDN emas) yuklanadi
  prepareZXingModule({
    overrides: { locateFile: (path: string, prefix: string) => (path.endsWith(".wasm") ? wasm.default : prefix + path) },
    fireImmediately: true,
  });
  return new BarcodeDetector({ formats: [...FORMATS] }) as unknown as Detector;
}

export function getDetector(): Promise<Detector> {
  if (!pending) {
    pending = nativeDetector().then((d) => d ?? zxingDetector());
    pending.catch(() => { pending = null; });
  }
  return pending;
}

/** Mahsulot shtrix kodi: 8–14 ta raqam (QR va boshqa kodlar e'tiborsiz qoldiriladi) */
export const isProductCode = (v: string) => /^\d{8,14}$/.test(v);

/** Rasm faylidan (galereya) shtrix kodni o'qish */
export async function detectInFile(file: File): Promise<string | null> {
  const detector = await getDetector();
  const bitmap = await createImageBitmap(file);
  try {
    const found = await detector.detect(bitmap);
    return found.map((b) => b.rawValue).find(isProductCode) ?? null;
  } finally {
    bitmap.close();
  }
}
