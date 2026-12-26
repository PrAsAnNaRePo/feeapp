const inr = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const inrShort = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });

/** 250050 -> "₹2,500.50" (Indian grouping). */
export function money(paise: number, opts: { short?: boolean } = {}): string {
  const rupees = paise / 100;
  return `₹${opts.short && Number.isInteger(rupees) ? inrShort.format(rupees) : inr.format(rupees)}`;
}

/** "2500.5" / "2,500" typed by a person -> 250050 paise, or null if not a valid amount. */
export function toPaise(input: string): number | null {
  const clean = input.replace(/[,\s₹]/g, "");
  if (!/^\d+(\.\d{1,2})?$/.test(clean)) return null;
  return Math.round(Number(clean) * 100);
}

export function rupees(paise: number | null | undefined): string {
  return paise == null ? "" : String(paise / 100);
}

// Fixed names: the en-IN locale writes "Sept", which clashes with "Sep" elsewhere.
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2026-08-05" -> "5 Aug 2026". Date-only strings are calendar dates, never shifted by timezone. */
export function date(iso: string | null | undefined, opts: { short?: boolean } = {}): string {
  if (!iso) return "";
  const d = iso.length === 10 ? new Date(`${iso}T00:00:00`) : new Date(iso);
  const text = `${d.getDate()} ${MONTHS[d.getMonth()]}`;
  return opts.short ? text : `${text} ${d.getFullYear()}`;
}

/** "+919876543210" -> "98765 43210" */
export function phone(e164: string | null | undefined): string {
  if (!e164) return "";
  const d = e164.replace(/^\+91/, "");
  return d.length === 10 ? `${d.slice(0, 5)} ${d.slice(5)}` : e164;
}

export function todayIso(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function monthIso(d = new Date()): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

export function monthLabel(iso: string): string {
  const [y, m] = iso.split("-").map(Number);
  return new Intl.DateTimeFormat("en-IN", { month: "long", year: "numeric" }).format(new Date(y, m - 1, 1));
}

export function shiftMonth(iso: string, by: number): string {
  const [y, m] = iso.split("-").map(Number);
  return monthIso(new Date(y, m - 1 + by, 1));
}
