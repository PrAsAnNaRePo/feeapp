/** One CSV cell: quoted when needed, and text a person typed can't run as a spreadsheet formula. */
export function csvCell(v: string | number): string {
  let s = String(v);
  if (typeof v === "string" && /^[=+\-@\t\r]/.test(s)) s = `'${s}`;
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

/** Download rows as a CSV file (with a BOM so Excel reads names in any script). */
export function downloadCsv(filename: string, header: string[], rows: (string | number)[][]): void {
  const text = [header, ...rows].map((r) => r.map(csvCell).join(",")).join("\r\n");
  const href = URL.createObjectURL(new Blob(["﻿", text], { type: "text/csv;charset=utf-8" }));
  Object.assign(document.createElement("a"), { href, download: filename }).click();
  URL.revokeObjectURL(href);
}

/** Paise as a plain rupee number for spreadsheets: 250000 -> "2500.00". */
export const rupeeCell = (paise: number): string => (paise / 100).toFixed(2);
