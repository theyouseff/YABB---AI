const MAX_SIDE = 1600;  // mayda detallar (dona soni, qoshiq/vilka) AI ga ko'rinsin

/** Telefondagi katta rasmni yuborishdan oldin kichraytiradi (tezroq yuklanadi). */
export async function compressImage(file: File): Promise<Blob> {
  try {
    const bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
    const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    canvas.getContext("2d")!.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    bitmap.close();
    const blob = await new Promise<Blob | null>((r) => canvas.toBlob(r, "image/jpeg", 0.9));
    return blob ?? file;
  } catch {
    // Brauzer formatni ocha olmasa (masalan HEIC) — asl faylni yuboramiz, server o'zi o'giradi
    return file;
  }
}
