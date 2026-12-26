import type { Schemas } from "./api";
import { money } from "./format";

export const WEEKDAYS = [
  { n: 1, short: "Mon" },
  { n: 2, short: "Tue" },
  { n: 3, short: "Wed" },
  { n: 4, short: "Thu" },
  { n: 5, short: "Fri" },
  { n: 6, short: "Sat" },
  { n: 7, short: "Sun" },
];

const RECURRENCE: Record<string, string> = {
  monthly: "month",
  quarterly: "quarter",
  yearly: "year",
};

/** "₹2,500 / month, due on the 5th" style summary of a group's fee. */
export function feeSummary(g: Schemas["GroupOut"]): string {
  const f = g.fee;
  if (g.billing_type === "attendance") return `${money(f.rate_per_class_paise ?? 0, { short: true })} per class attended`;
  if (f.recurrence === "one_time") {
    return f.installments.length
      ? `${money(f.amount_paise ?? 0, { short: true })} in ${f.installments.length} installments`
      : `${money(f.amount_paise ?? 0, { short: true })} once`;
  }
  return `${money(f.amount_paise ?? 0, { short: true })} / ${RECURRENCE[f.recurrence ?? ""]}, due on the ${ordinal(f.due_day ?? 1)}`;
}

export function ordinal(n: number): string {
  const s = ["th", "st", "nd", "rd"];
  const v = n % 100;
  return n + (s[(v - 20) % 10] || s[v] || s[0]);
}

export function weekdaysLabel(days: number[]): string {
  if (!days.length) return "No fixed days";
  return WEEKDAYS.filter((d) => days.includes(d.n))
    .map((d) => d.short)
    .join(", ");
}
