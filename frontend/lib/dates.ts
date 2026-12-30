/** Calendar dates are ISO strings (YYYY-MM-DD) everywhere, so no time zone can shift a day. */
const MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
const DAY_MS = 86_400_000;

const toMs = (iso: string) => Date.parse(`${iso}T00:00:00Z`);
const toIso = (ms: number) => new Date(ms).toISOString().slice(0, 10);

export function isIsoDate(value: string): boolean {
  return /^\d{4}-\d{2}-\d{2}$/.test(value) && !Number.isNaN(toMs(value)) && toIso(toMs(value)) === value;
}

export const addDays = (iso: string, days: number) => toIso(toMs(iso) + days * DAY_MS);
export const daysBetween = (from: string, to: string) => Math.round((toMs(to) - toMs(from)) / DAY_MS);
export const monthOf = (iso: string) => `${iso.slice(0, 7)}-01`;

export function addMonths(iso: string, months: number): string {
  const index = Number(iso.slice(0, 4)) * 12 + Number(iso.slice(5, 7)) - 1 + months;
  return `${String(Math.floor(index / 12)).padStart(4, "0")}-${String((index % 12) + 1).padStart(2, "0")}-01`;
}

export const monthEnd = (iso: string) => addDays(addMonths(iso, 1), -1);
export const daysInMonth = (iso: string) => Number(monthEnd(iso).slice(8));

export function eachDay(start: string, end: string): string[] {
  const days: string[] = [];
  for (let day = start; day <= end; day = addDays(day, 1)) days.push(day);
  return days;
}

export function eachMonth(start: string, end: string): string[] {
  const months: string[] = [];
  for (let month = monthOf(start); month <= end; month = addMonths(month, 1)) months.push(month);
  return months;
}

export const todayInBogota = () => new Intl.DateTimeFormat("en-CA", { timeZone: "America/Bogota" }).format(new Date());

const monthName = (iso: string) => MONTHS[Number(iso.slice(5, 7)) - 1];
export const formatShortDay = (iso: string) => `${iso.slice(8)} ${monthName(iso)}`;
export const formatDay = (iso: string) => `${formatShortDay(iso)} ${iso.slice(0, 4)}`;
export const formatMonth = (iso: string) => `${monthName(iso)} ${iso.slice(0, 4)}`;

/** Timestamp from the backend, shown in Colombian time: "30 dic 2026, 09:00". */
export function formatTimestamp(timestamp: string): string {
  const date = new Date(timestamp);
  const day = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Bogota" }).format(date);
  const time = new Intl.DateTimeFormat("en-GB", { timeZone: "America/Bogota", hour: "2-digit", minute: "2-digit" }).format(date);
  return `${formatDay(day)}, ${time}`;
}
