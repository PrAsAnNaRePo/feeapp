"use client";

import { useState } from "react";
import { usePopover } from "@/components/ui";

/** A month is counted as year * 12 + monthIndex so ranges are plain number comparisons. */
export type Period = { from: number; to: number } | "all";

const SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

const thisMonth = () => {
  const d = new Date();
  return d.getFullYear() * 12 + d.getMonth();
};
const year = (m: number) => Math.floor(m / 12);
const ym = (m: number) => `${year(m)}-${String((m % 12) + 1).padStart(2, "0")}`;
const parseYm = (s: string) => {
  const match = /^(\d{4})-(\d{2})$/.exec(s);
  return match ? Number(match[1]) * 12 + Number(match[2]) - 1 : null;
};

/** URL form: "all", "2026-09" or "2026-06_2026-09". Missing or invalid means this month. */
export function parsePeriod(raw: string | null): Period {
  if (raw === "all") return "all";
  const [a, b] = (raw ?? "").split("_").map(parseYm);
  const now = thisMonth();
  if (a == null || a > now) return { from: now, to: now };
  const to = b == null ? a : Math.min(b, now);
  return to < a ? { from: a, to: a } : { from: a, to };
}

export function periodParam(p: Period): string | null {
  if (p === "all") return "all";
  const now = thisMonth();
  if (p.from === now && p.to === now) return null;
  return p.from === p.to ? ym(p.from) : `${ym(p.from)}_${ym(p.to)}`;
}

export function periodLabel(p: Period): string {
  if (p === "all") return "All time";
  if (p.from === p.to) return `${LONG[p.from % 12]} ${year(p.from)}`;
  const sameYear = year(p.from) === year(p.to);
  return `${SHORT[p.from % 12]}${sameYear ? "" : ` ${year(p.from)}`} – ${SHORT[p.to % 12]} ${year(p.to)}`;
}

/** First and last day of the period; `to` is left open for the current month (the API means "today"). */
export function periodDates(p: Exclude<Period, "all">): { range_from: string; range_to?: string } {
  const last = new Date(year(p.to), (p.to % 12) + 1, 0).getDate();
  return {
    range_from: `${ym(p.from)}-01`,
    ...(p.to === thisMonth() ? {} : { range_to: `${ym(p.to)}-${String(last).padStart(2, "0")}` }),
  };
}

function presets(): { label: string; value: Period }[] {
  const now = thisMonth();
  const fyStart = year(now) * 12 + 3 <= now ? year(now) * 12 + 3 : (year(now) - 1) * 12 + 3; // India: April
  return [
    { label: "This month", value: { from: now, to: now } },
    { label: "Last month", value: { from: now - 1, to: now - 1 } },
    { label: "Last 3 months", value: { from: now - 2, to: now } },
    { label: "This financial year", value: { from: fyStart, to: now } },
    { label: "All time", value: "all" },
  ];
}

const same = (a: Period, b: Period) =>
  a === "all" || b === "all" ? a === b : a.from === b.from && a.to === b.to;

export function MonthRangePicker({ value, onChange }: { value: Period; onChange: (p: Period) => void }) {
  const { open, setOpen, wrap, trigger } = usePopover();

  const choose = (p: Period) => {
    onChange(p);
    setOpen(false);
    trigger.current?.focus();
  };

  return (
    <div ref={wrap} className="relative">
      <button
        ref={trigger}
        type="button"
        className="input inline-flex w-auto items-center gap-2.5 font-medium"
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        {periodLabel(value)}
        <svg width="10" height="6" viewBox="0 0 10 6" aria-hidden className={`text-muted transition-transform ${open ? "rotate-180" : ""}`}>
          <path d="M1 1l4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>
      {open && <Panel value={value} onChoose={choose} />}
    </div>
  );
}

function Panel({ value, onChoose }: { value: Period; onChoose: (p: Period) => void }) {
  const now = thisMonth();
  // `picking` = a start month is chosen and the next click sets the end.
  const [draft, setDraft] = useState<{ from: number; to: number; picking: boolean } | null>(
    value === "all" ? null : { ...value, picking: false },
  );
  const [shownYear, setShownYear] = useState(year(value === "all" ? now : value.to));
  const [hover, setHover] = useState<number | null>(null);

  const click = (m: number) => {
    if (draft?.picking) setDraft({ from: Math.min(draft.from, m), to: Math.max(draft.from, m), picking: false });
    else setDraft({ from: m, to: m, picking: true });
  };

  // While picking, preview the range up to the hovered month.
  const lo = draft ? (draft.picking && hover != null ? Math.min(draft.from, hover) : draft.from) : null;
  const hi = draft ? (draft.picking && hover != null ? Math.max(draft.from, hover) : draft.to) : null;

  return (
    <div
      role="dialog"
      aria-label="Choose period"
      className="sheet fixed inset-x-4 bottom-4 z-30 flex flex-col border border-rule shadow-[0_3px_8px_-3px_rgba(22,33,27,0.22)] sm:absolute sm:inset-x-auto sm:bottom-auto sm:right-0 sm:top-full sm:mt-2 sm:w-[440px] sm:flex-row"
    >
      <ul className="flex flex-wrap gap-1 border-b border-rule p-2 sm:w-[160px] sm:flex-col sm:flex-nowrap sm:border-b-0 sm:border-r">
        {presets().map((p) => (
          <li key={p.label}>
            <button
              type="button"
              onClick={() => onChoose(p.value)}
              className={`w-full whitespace-nowrap rounded-md px-3 py-1.5 text-left text-[13px] hover:bg-band ${
                same(p.value, value) ? "bg-band font-medium text-ink" : "text-muted"
              }`}
            >
              {p.label}
            </button>
          </li>
        ))}
      </ul>

      <div className="flex-1 p-4">
        <div className="mb-3 flex items-center justify-between">
          <YearStep dir={-1} onClick={() => setShownYear(shownYear - 1)} />
          <span className="num font-semibold">{shownYear}</span>
          <YearStep dir={1} onClick={() => setShownYear(shownYear + 1)} disabled={shownYear >= year(now)} />
        </div>
        <div className="grid grid-cols-3 gap-1" onPointerLeave={() => setHover(null)}>
          {SHORT.map((name, i) => {
            const m = shownYear * 12 + i;
            const future = m > now;
            const end = lo != null && (m === lo || m === hi);
            const inside = lo != null && hi != null && m > lo && m < hi;
            return (
              <button
                key={name}
                type="button"
                disabled={future}
                aria-pressed={end || inside}
                aria-label={`${LONG[i]} ${shownYear}`}
                onClick={() => click(m)}
                onPointerEnter={() => setHover(m)}
                className={`h-9 rounded-md text-[13px] ${
                  end
                    ? "bg-accent font-medium text-accent-ink"
                    : inside
                      ? "bg-band text-ink"
                      : future
                        ? "text-faint/60"
                        : `hover:bg-band ${m === now ? "font-semibold text-accent" : "text-ink"}`
                }`}
              >
                {name}
              </button>
            );
          })}
        </div>
        <div className="mt-4 flex items-center justify-between gap-3 border-t border-rule pt-3">
          <p className="min-w-0 text-[13px] text-muted">
            {!draft
              ? "Pick a month, or a start and end month."
              : draft.picking
                ? "Now pick an end month."
                : periodLabel(draft)}
          </p>
          <button
            type="button"
            className="btn btn-primary btn-sm shrink-0"
            disabled={!draft}
            onClick={() => draft && onChoose({ from: draft.from, to: draft.to })}
          >
            Apply
          </button>
        </div>
      </div>
    </div>
  );
}

function YearStep({ dir, onClick, disabled }: { dir: 1 | -1; onClick: () => void; disabled?: boolean }) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-label={dir < 0 ? "Previous year" : "Next year"}
      className="grid size-7 place-items-center rounded-md text-muted hover:bg-band hover:text-ink disabled:opacity-30 disabled:hover:bg-transparent"
    >
      <svg width="6" height="10" viewBox="0 0 6 10" aria-hidden>
        <path d={dir < 0 ? "M5 1L1 5l4 4" : "M1 1l4 4-4 4"} fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    </button>
  );
}
