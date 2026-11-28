const MONTHS = ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr"];
const WEEKDAYS_SHORT = ["Ya", "Du", "Se", "Ch", "Pa", "Ju", "Sh"];
const WEEKDAYS = ["Yakshanba", "Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba"];

export const n0 = (x: number) => Math.round(x).toLocaleString("ru-RU");

/** "2026-11-27" → Date (mahalliy vaqtda, UTC siljishisiz) */
export function parseDay(iso: string): Date {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d);
}

export function dayTitle(iso: string, todayIso?: string): string {
  if (iso === todayIso) return "Bugun";
  const d = parseDay(iso);
  return `${WEEKDAYS[d.getDay()]}, ${d.getDate()}-${MONTHS[d.getMonth()]}`;
}

export const weekdayShort = (iso: string) => WEEKDAYS_SHORT[parseDay(iso).getDay()];

export function timeHM(isoDateTime: string, timeZone: string): string {
  try {
    return new Intl.DateTimeFormat("ru-RU", { hour: "2-digit", minute: "2-digit", timeZone }).format(
      new Date(isoDateTime),
    );
  } catch {
    return new Date(isoDateTime).toTimeString().slice(0, 5);
  }
}
