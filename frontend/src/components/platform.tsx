"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { type Period, parsePeriod, periodDates, periodLabel, periodParam } from "@/components/month-range";
import { AmountInput, Dialog, ErrorNote, Field, notify, useAction } from "@/components/ui";
import { api, call, type Schemas } from "@/lib/api";
import { date, rupees, toPaise, todayIso } from "@/lib/format";
import { useUrlState } from "@/lib/url-state";

export type Center = Schemas["CenterDetail"];
type Row = Schemas["CenterRow"];

export const PAY_MODES = [
  { value: "upi_direct", label: "UPI" },
  { value: "bank_transfer", label: "Bank transfer" },
  { value: "cash", label: "Cash" },
  { value: "cheque", label: "Cheque" },
] as const;
export const MODE_LABEL: Record<string, string> = Object.fromEntries(PAY_MODES.map((m) => [m.value, m.label]));

const ALL_TIME_FROM = "2000-01-01"; // earlier than any center

/** The console's period (?period=, same picker as the center dashboard), shared by its pages. */
export function usePlatformPeriod() {
  const url = useUrlState();
  const period = parsePeriod(url.get("period"));
  const query = period === "all" ? { range_from: ALL_TIME_FROM } : periodDates(period);
  const raw = url.get("period");
  return {
    period,
    query,
    /** " in December 2026", " in Sep – Nov 2026" or ", all time": appended to a label. */
    within: period === "all" ? ", all time" : ` in ${periodLabel(period)}`,
    /** Keeps the period when linking between console pages. */
    qs: raw ? `?period=${encodeURIComponent(raw)}` : "",
    setPeriod: (p: Period) => url.set({ period: periodParam(p) }),
  };
}

/** Days from an ISO date to today (positive = in the past). */
export function daysSince(iso: string): number {
  return Math.round((Date.parse(`${todayIso()}T00:00:00`) - Date.parse(`${iso}T00:00:00`)) / 864e5);
}

/** Same day next month(s), clamped to the month's end: matches the server. */
export function shiftMonths(iso: string, months: number): string {
  const [y, m, d] = iso.split("-").map(Number);
  const total = y * 12 + (m - 1) + months;
  const ny = Math.floor(total / 12);
  const nm = (total % 12) + 1;
  const last = new Date(ny, nm, 0).getDate();
  return `${ny}-${String(nm).padStart(2, "0")}-${String(Math.min(d, last)).padStart(2, "0")}`;
}

function dayBefore(iso: string): string {
  const d = new Date(`${iso}T00:00:00`);
  d.setDate(d.getDate() - 1);
  return d.toLocaleDateString("en-CA");
}

/** Subscription status as type, not a chip: warn only when it needs you. */
export function SubStatus({ c, detail = false }: { c: Row; detail?: boolean }) {
  if (c.status === "suspended") return <span className="text-faint">Suspended</span>;
  if (c.status === "overdue") {
    const days = daysSince(c.next_due_on);
    return (
      <span className="font-medium text-warn">
        Overdue{detail ? "" : <span className="font-normal"> · {days} {days === 1 ? "day" : "days"}</span>}
      </span>
    );
  }
  return <span className="text-accent">Active</span>;
}

/** Refresh the list and the center's page (every period) after a change. */
function useSaved() {
  const qc = useQueryClient();
  return (c: Center) => {
    qc.invalidateQueries({ queryKey: ["platform", "centers"] });
    qc.invalidateQueries({ queryKey: ["platform", "center", c.id] });
  };
}

// ---- add / edit a center ----------------------------------------------------------------

export function CenterDialog({ center, onClose }: { center: Center | null; onClose: () => void }) {
  const router = useRouter();
  const saved = useSaved();
  const [form, setForm] = useState({
    name: center?.name ?? "",
    owner_name: "",
    owner_email: "",
    owner_password: "",
    contact_phone: center?.contact_phone?.replace(/^\+91/, "") ?? "",
    price: rupees(center?.price_paise ?? null),
    due_on: center?.next_due_on ?? todayIso(),
  });
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [k]: e.target.value });
  const save = useAction(async () => {
    const price_paise = form.price.trim() === "" ? 0 : toPaise(form.price);
    if (price_paise === null) throw new Error("Enter a valid monthly price");
    const contact_phone = form.contact_phone.trim() || null;
    if (center) {
      const c = await call(
        api.PATCH("/api/v1/platform/centers/{center_id}", {
          params: { path: { center_id: center.id } },
          body: {
            name: form.name,
            contact_phone,
            price_paise,
            next_due_on: form.due_on,
            ...(form.owner_password ? { owner_password: form.owner_password } : {}),
          },
        }),
      );
      saved(c);
      notify(form.owner_password ? "Saved. Share the new password with the owner." : "Saved");
      onClose();
    } else {
      const c = await call(
        api.POST("/api/v1/platform/centers", {
          body: {
            name: form.name,
            owner_name: form.owner_name,
            owner_email: form.owner_email,
            owner_password: form.owner_password,
            contact_phone,
            price_paise,
            first_due_on: form.due_on,
          },
        }),
      );
      saved(c);
      notify(`${c.name} added. Share the email and password with the owner.`);
      onClose(); // Next keeps the list page mounted (hidden): an open modal would block the next page
      router.push(`/platform/centers/${c.id}`);
    }
  });

  return (
    <Dialog open onClose={onClose} title={center ? `Edit ${center.name}` : "Add center"}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          save.run();
        }}
      >
        <Field label="Center name">
          <input className="input" required maxLength={120} value={form.name} onChange={set("name")} autoFocus />
        </Field>
        {!center && (
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Owner's name">
              <input className="input" required maxLength={120} value={form.owner_name} onChange={set("owner_name")} />
            </Field>
            <Field label="Owner's email" hint="They sign in with this.">
              <input className="input" type="email" required value={form.owner_email} onChange={set("owner_email")} />
            </Field>
          </div>
        )}
        <Field
          label={center ? "New owner password (optional)" : "Starting password"}
          hint={center ? "Only if the owner forgot theirs. Leave blank to keep it." : "At least 8 characters. They can change it after signing in."}
        >
          <input
            className="input"
            type="text"
            autoComplete="off"
            required={!center}
            minLength={8}
            maxLength={128}
            value={form.owner_password}
            onChange={set("owner_password")}
          />
        </Field>
        <Field label="Contact phone (optional)">
          <input className="input num" inputMode="tel" value={form.contact_phone} onChange={set("contact_phone")} />
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Monthly price" hint="All taxes included.">
            <AmountInput value={form.price} onChange={(price) => setForm({ ...form, price })} required />
          </Field>
          <Field
            label={center ? "Next payment due" : "First payment due"}
            hint={center ? "Recording a payment moves this on. Change it only to fix a mistake." : undefined}
          >
            <input className="input" type="date" required value={form.due_on} onChange={set("due_on")} />
          </Field>
        </div>
        <ErrorNote error={save.error} />
        <button className="btn btn-primary" disabled={save.busy}>
          {save.busy ? "Saving…" : center ? "Save" : "Add center"}
        </button>
      </form>
    </Dialog>
  );
}

// ---- record a payment ----------------------------------------------------------------------

const MONTH_CHOICES = [1, 2, 3, 6, 12];

export function PaymentDialog({ center, onClose }: { center: Center; onClose: () => void }) {
  const saved = useSaved();
  const [months, setMonths] = useState(1);
  const [amount, setAmount] = useState<string | null>(null); // null = price x months
  const [mode, setMode] = useState<(typeof PAY_MODES)[number]["value"]>("upi_direct");
  const [paidOn, setPaidOn] = useState(todayIso());
  const [reference, setReference] = useState("");
  const shown = amount ?? rupees(center.price_paise * months);
  const nextDue = shiftMonths(center.next_due_on, months);
  const save = useAction(async () => {
    const amount_paise = toPaise(shown);
    if (!amount_paise) throw new Error("Enter a valid amount");
    const c = await call(
      api.POST("/api/v1/platform/centers/{center_id}/payments", {
        params: { path: { center_id: center.id } },
        body: { amount_paise, months, mode, paid_on: paidOn, reference: reference || null },
      }),
    );
    saved(c);
    notify(`Payment recorded. Next payment due ${date(c.next_due_on)}.`);
    onClose();
  });

  return (
    <Dialog open onClose={onClose} title={`Payment from ${center.name}`}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          save.run();
        }}
      >
        <div className="grid grid-cols-2 gap-4">
          <Field label="Months it pays for">
            <select className="input" value={months} onChange={(e) => setMonths(Number(e.target.value))} autoFocus>
              {MONTH_CHOICES.map((m) => (
                <option key={m} value={m}>
                  {m} {m === 1 ? "month" : "months"}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Amount">
            <AmountInput value={shown} onChange={setAmount} required />
          </Field>
          <Field label="Paid by">
            <select className="input" value={mode} onChange={(e) => setMode(e.target.value as typeof mode)}>
              {PAY_MODES.map((m) => (
                <option key={m.value} value={m.value}>
                  {m.label}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Date">
            <input className="input" type="date" max={todayIso()} required value={paidOn} onChange={(e) => setPaidOn(e.target.value)} />
          </Field>
        </div>
        <Field label="Reference (optional)" hint="UTR or cheque no.">
          <input className="input" maxLength={120} value={reference} onChange={(e) => setReference(e.target.value)} />
        </Field>
        <p className="rounded-lg bg-paper px-3 py-2.5 text-[13px] text-muted">
          Covers {date(center.next_due_on)} to {date(dayBefore(nextDue))}. The next payment will be due{" "}
          <span className="font-medium text-ink">{date(nextDue)}</span>.
        </p>
        <ErrorNote error={save.error} />
        <button className="btn btn-primary" disabled={save.busy}>
          {save.busy ? "Saving…" : "Record payment"}
        </button>
      </form>
    </Dialog>
  );
}

// ---- confirmations ---------------------------------------------------------------------------

export function SuspendDialog({ center, onClose }: { center: Center; onClose: () => void }) {
  const saved = useSaved();
  const save = useAction(async () => {
    const c = await call(
      api.PATCH("/api/v1/platform/centers/{center_id}", { params: { path: { center_id: center.id } }, body: { suspended: true } }),
    );
    saved(c);
    notify(`${c.name} is suspended`);
    onClose();
  });
  return (
    <Dialog open onClose={onClose} title={`Suspend ${center.name}?`}>
      <div className="space-y-4">
        <p className="text-muted">
          Everyone at this center, teachers included, is signed out and can&apos;t sign in until you reactivate it. Nothing is deleted.
        </p>
        <ErrorNote error={save.error} />
        <div className="flex gap-2">
          <button className="btn btn-danger" disabled={save.busy} onClick={() => save.run()}>
            {save.busy ? "Suspending…" : "Suspend center"}
          </button>
          <button className="btn btn-quiet" onClick={onClose}>
            Cancel
          </button>
        </div>
      </div>
    </Dialog>
  );
}

export function RemovePaymentDialog({
  center,
  payment,
  onClose,
}: {
  center: Center;
  payment: Center["payments"][number];
  onClose: () => void;
}) {
  const saved = useSaved();
  const save = useAction(async () => {
    const c = await call(
      api.DELETE("/api/v1/platform/centers/{center_id}/payments/{payment_id}", {
        params: { path: { center_id: center.id, payment_id: payment.id } },
      }),
    );
    saved(c);
    notify("Payment removed");
    onClose();
  });
  return (
    <Dialog open onClose={onClose} title="Remove this payment?">
      <div className="space-y-4">
        <p className="text-muted">
          Use this only for a payment recorded by mistake. The next payment due date goes back to{" "}
          <span className="font-medium text-ink">{date(payment.covers_from)}</span>.
        </p>
        <ErrorNote error={save.error} />
        <div className="flex gap-2">
          <button className="btn btn-danger" disabled={save.busy} onClick={() => save.run()}>
            {save.busy ? "Removing…" : "Remove payment"}
          </button>
          <button className="btn btn-quiet" onClick={onClose}>
            Cancel
          </button>
        </div>
      </div>
    </Dialog>
  );
}
