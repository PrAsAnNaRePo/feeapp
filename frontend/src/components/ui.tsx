"use client";

import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { money } from "@/lib/format";

export function cx(...c: (string | false | null | undefined)[]) {
  return c.filter(Boolean).join(" ");
}

// ---- popover: closes on an outside press or Escape, then returns focus to its trigger ----

export function usePopover() {
  const [open, setOpen] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      if (!wrap.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setOpen(false);
      trigger.current?.focus();
    };
    document.addEventListener("pointerdown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);
  return { open, setOpen, wrap, trigger };
}

// ---- page frame -------------------------------------------------------------------

export function PageHeader({
  title,
  titleAside,
  children,
  meta,
}: {
  title: string;
  titleAside?: React.ReactNode; // a control that sits beside the title, e.g. a switch
  meta?: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <header className="mb-7 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <h1 className="display text-[30px] leading-[1.15] text-ink">{title}</h1>
          {titleAside}
        </div>
        {meta && <div className="mt-1.5 text-muted">{meta}</div>}
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </header>
  );
}

export function Empty({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div className="px-6 py-16 text-center">
      <p className="display text-xl text-ink">{title}</p>
      {children && <div className="mx-auto mt-2 max-w-sm text-muted">{children}</div>}
    </div>
  );
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return <p className="px-6 py-16 text-center text-faint">{label}…</p>;
}

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  return (
    <p role="alert" className="rounded-md bg-[#f6ebe7] px-3 py-2 text-warn">
      {error instanceof Error ? error.message : String(error)}
    </p>
  );
}

// ---- money & status -----------------------------------------------------------------

export function Money({ paise, className }: { paise: number; className?: string }) {
  return <span className={cx("num whitespace-nowrap", className)}>{money(paise)}</span>;
}

const STATUS: Record<string, string> = {
  pending: "Pending",
  partial: "Part paid",
  paid: "Paid",
  cancelled: "Cancelled",
};

/** Status as type, not chips: ink weight for paid, warn colour only when overdue. */
export function DueStatus({ status, overdue }: { status: string; overdue?: boolean }) {
  if (overdue) return <span className="font-medium text-warn">Overdue{status === "partial" ? " · part paid" : ""}</span>;
  return (
    <span className={cx(status === "paid" ? "font-medium text-accent" : "text-muted", status === "cancelled" && "line-through decoration-1")}>
      {STATUS[status] ?? status}
    </span>
  );
}

// ---- form pieces ---------------------------------------------------------------------

export function Field({
  label,
  hint,
  children,
  className,
}: {
  label: string;
  hint?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <label className={cx("block", className)}>
      <span className="mb-1.5 block text-[13px] font-medium text-ink">{label}</span>
      {children}
      {hint && <span className="mt-1.5 block text-[12px] text-muted">{hint}</span>}
    </label>
  );
}

/** Rupee amount input that reports paise (or null while invalid). */
export function AmountInput({
  value,
  onChange,
  ...rest
}: { value: string; onChange: (v: string) => void } & Omit<
  React.InputHTMLAttributes<HTMLInputElement>,
  "value" | "onChange"
>) {
  return (
    <div className="relative">
      <span className="pointer-events-none absolute inset-y-0 left-3 flex items-center text-muted">₹</span>
      <input
        inputMode="decimal"
        className="input num pl-7"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        {...rest}
      />
    </div>
  );
}

export function Segmented<T extends string>({
  value,
  onChange,
  options,
  label,
}: {
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: string }[];
  label: string;
}) {
  return (
    <div role="tablist" aria-label={label} className="inline-flex rounded-lg bg-band p-0.5">
      {options.map((o) => (
        <button
          key={o.value}
          role="tab"
          type="button"
          aria-selected={value === o.value}
          onClick={() => onChange(o.value)}
          className={cx(
            "h-8 whitespace-nowrap rounded-md px-3 text-[13px] transition-colors",
            value === o.value ? "bg-sheet font-medium text-ink shadow-[0_1px_2px_rgb(22_33_27/0.08)]" : "text-muted hover:text-ink",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

// ---- switch ----------------------------------------------------------------------------

/** On/off switch with its state written beside it ("Active" / "Inactive"). */
export function Switch({
  checked,
  onChange,
  label,
  busy,
  onText = "Active",
  offText = "Inactive",
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  label: string; // stable accessible name; the visible text shows the state
  busy?: boolean;
  onText?: string;
  offText?: string;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={busy}
      onClick={() => onChange(!checked)}
      className="group inline-flex items-center gap-2 rounded-md py-1 text-[13px] font-medium disabled:opacity-60"
    >
      <span className={cx("relative h-[18px] w-8 shrink-0 rounded-full transition-colors", checked ? "bg-accent" : "bg-faint/50 group-hover:bg-faint/70")}>
        <span className={cx("absolute left-[2px] top-[2px] size-[14px] rounded-full bg-sheet transition-transform", checked && "translate-x-[14px]")} />
      </span>
      <span className={checked ? "text-accent" : "text-muted"}>{checked ? onText : offText}</span>
    </button>
  );
}

// ---- dialog --------------------------------------------------------------------------

export function Dialog({
  open,
  onClose,
  title,
  children,
  drawer,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: React.ReactNode;
  drawer?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog
      ref={ref}
      className={drawer ? "drawer" : undefined}
      onClose={onClose}
      onClick={(e) => e.target === ref.current && onClose()}
      aria-label={title}
    >
      {open && (
        <div className="p-6">
          <div className="mb-5 flex items-start justify-between gap-4">
            <h2 className="display text-[22px] leading-tight">{title}</h2>
            <button type="button" onClick={onClose} className="btn btn-quiet btn-sm -mr-2 -mt-1 text-muted" aria-label="Close">
              Close
            </button>
          </div>
          {children}
        </div>
      )}
    </dialog>
  );
}

// ---- toast (one line, bottom-left, auto-dismiss) -----------------------------------------

let toastMsg: string | null = null;
const listeners = new Set<() => void>();
let timer: ReturnType<typeof setTimeout> | undefined;

export function notify(message: string) {
  toastMsg = message;
  listeners.forEach((l) => l());
  clearTimeout(timer);
  timer = setTimeout(() => {
    toastMsg = null;
    listeners.forEach((l) => l());
  }, 3200);
}

export function Toaster() {
  const msg = useSyncExternalStore(
    (l) => (listeners.add(l), () => listeners.delete(l)),
    () => toastMsg,
    () => null,
  );
  return (
    <div aria-live="polite" className="pointer-events-none fixed bottom-5 left-1/2 z-50 -translate-x-1/2">
      {msg && <div className="rounded-lg bg-ink px-4 py-2.5 text-[13px] text-accent-ink">{msg}</div>}
    </div>
  );
}

/** Small async-action state for buttons: busy flag + last error. */
export function useAction<A extends unknown[]>(fn: (...a: A) => Promise<unknown>) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const run = async (...a: A) => {
    setBusy(true);
    setError(null);
    try {
      return await fn(...a);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return { run, busy, error, setError };
}
