"use client";

import { useId, useState } from "react";
import { cx, usePopover } from "@/components/ui";

/** 1st, 2nd, 3rd, 4th ... 21st, 22nd, 23rd, 28th */
export function ordinal(n: number): string {
  const s = n % 100 >= 11 && n % 100 <= 13 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" } as Record<number, string>)[n % 10] ?? "th";
  return `${n}${s}`;
}

const DAYS = Array.from({ length: 28 }, (_, i) => i + 1); // 28 so every month has the day

/**
 * Pick days of the month on a calendar-style grid. With max 1 a click picks and closes;
 * with more, clicks toggle and a pick past the limit explains the limit instead.
 */
export function DayPicker({
  label,
  value,
  onChange,
  max = 1,
  marked,
  markedNote,
  limitNote,
  empty = "Pick a day",
}: {
  label: string;
  value: number[];
  onChange: (days: number[]) => void;
  max?: number;
  marked?: number; // e.g. the due day, shown for reference while picking reminders
  markedNote?: string;
  limitNote?: string;
  empty?: string;
}) {
  const { open, setOpen, wrap, trigger } = usePopover();
  const [overLimit, setOverLimit] = useState(false);
  const labelId = useId();
  const sorted = [...value].sort((a, b) => a - b);
  const summary = sorted.length ? `${sorted.map(ordinal).join(" and ")} of the month` : empty;

  const pick = (d: number) => {
    if (max === 1) {
      onChange([d]);
      setOpen(false);
      trigger.current?.focus();
      return;
    }
    if (value.includes(d)) {
      onChange(value.filter((x) => x !== d));
      setOverLimit(false);
    } else if (value.length >= max) {
      setOverLimit(true);
    } else {
      onChange([...value, d]);
    }
  };

  return (
    <div>
      <span id={labelId} className="mb-1.5 block text-[13px] font-medium text-ink">
        {label}
      </span>
      <div ref={wrap} className="relative">
        <button
          ref={trigger}
          type="button"
          className="input inline-flex w-full items-center justify-between gap-2.5"
          aria-haspopup="dialog"
          aria-expanded={open}
          aria-labelledby={labelId}
          aria-describedby={`${labelId}-value`}
          onClick={() => {
            setOverLimit(false);
            setOpen(!open);
          }}
        >
          <span id={`${labelId}-value`} className={cx("truncate", !sorted.length && "text-muted")}>
            {summary}
          </span>
          <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden className="shrink-0 text-muted">
            <rect x="1.5" y="2.5" width="11" height="10" rx="2" fill="none" stroke="currentColor" strokeWidth="1.3" />
            <path d="M1.5 5.5h11M4.5 1v3M9.5 1v3" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" />
          </svg>
        </button>
        {open && (
          <div
            role="dialog"
            aria-labelledby={labelId}
            className="sheet absolute left-0 top-full z-30 mt-2 w-[min(296px,calc(100vw-32px))] border border-rule p-3 shadow-[0_3px_8px_-3px_rgba(22,33,27,0.22)]"
          >
            <div className="grid grid-cols-7 gap-1">
              {DAYS.map((d) => {
                const on = value.includes(d);
                return (
                  <button
                    key={d}
                    type="button"
                    aria-pressed={on}
                    aria-label={`${ordinal(d)}${d === marked && markedNote ? `, ${markedNote}` : ""}`}
                    onClick={() => pick(d)}
                    className={cx(
                      "num h-9 rounded-md text-[13px]",
                      on
                        ? "bg-accent font-medium text-accent-ink"
                        : d === marked
                          ? "font-semibold text-accent ring-1 ring-inset ring-accent/40 hover:bg-band"
                          : "text-ink hover:bg-band",
                    )}
                  >
                    {d}
                  </button>
                );
              })}
            </div>
            {(max > 1 || (marked && markedNote)) && (
              <div className="mt-3 flex items-center justify-between gap-3 border-t border-rule pt-3">
                <p className={cx("min-w-0 text-[12px]", overLimit ? "font-medium text-warn" : "text-muted")} role={overLimit ? "alert" : undefined}>
                  {overLimit ? limitNote : marked && markedNote ? `Outlined: ${markedNote}` : " "}
                </p>
                {max > 1 && (
                  <button
                    type="button"
                    className="btn btn-primary btn-sm shrink-0"
                    onClick={() => {
                      setOpen(false);
                      trigger.current?.focus();
                    }}
                  >
                    Done
                  </button>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
