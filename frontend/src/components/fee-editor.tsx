"use client";

import { DayPicker } from "@/components/day-picker";
import { AmountInput, Field, Segmented, cx } from "@/components/ui";
import type { Schemas } from "@/lib/api";
import { rupees, toPaise } from "@/lib/format";

type Installment = { label: string; value: string; rule: "on_join" | "fixed_date" | "offset_days"; date: string; days: string };

export type FeeState = {
  type: "fixed" | "attendance";
  amount: string;
  recurrence: "one_time" | "monthly" | "quarterly" | "yearly";
  dueDay: string;
  split: boolean;
  splitBy: "percent" | "amount";
  installments: Installment[];
  rate: string;
};

export const emptyFee: FeeState = {
  type: "fixed",
  amount: "",
  recurrence: "monthly",
  dueDay: "5",
  split: false,
  splitBy: "percent",
  installments: [
    { label: "On joining", value: "50", rule: "on_join", date: "", days: "" },
    { label: "Second installment", value: "50", rule: "offset_days", date: "", days: "60" },
  ],
  rate: "",
};

export function feeFromGroup(g: Schemas["GroupOut"]): FeeState {
  const f = g.fee;
  return {
    ...emptyFee,
    type: g.billing_type,
    amount: rupees(f.amount_paise),
    recurrence: f.recurrence ?? "monthly",
    dueDay: String(f.due_day ?? 5),
    split: f.installments.length > 0,
    splitBy: "amount",
    installments: f.installments.length
      ? f.installments.map((i) => ({
          label: i.label,
          value: rupees(i.amount_paise),
          rule: i.due_rule,
          date: i.due_date ?? "",
          days: String(i.offset_days ?? ""),
        }))
      : emptyFee.installments,
    rate: rupees(f.rate_per_class_paise),
  };
}

/** Form state -> API body. Throws a readable Error for anything the user must fix. */
export function feeToApi(s: FeeState): Schemas["FixedFeeIn"] | Schemas["AttendanceFeeIn"] {
  if (s.type === "attendance") {
    const rate = toPaise(s.rate);
    if (!rate) throw new Error("Enter a valid fee per class");
    return { type: "attendance", rate_per_class_paise: rate, cycle: "monthly" };
  }
  const amount = toPaise(s.amount);
  if (!amount) throw new Error("Enter a valid fee amount");
  const recurring = s.recurrence !== "one_time";
  const fee: Schemas["FixedFeeIn"] = {
    type: "fixed",
    amount_paise: amount,
    recurrence: s.recurrence,
    due_day: recurring ? Number(s.dueDay) : null,
  };
  if (!recurring && s.split) {
    fee.installments = s.installments.map((i, n) => {
      const base = {
        label: i.label || `Installment ${n + 1}`,
        due_rule: i.rule,
        due_date: i.rule === "fixed_date" ? i.date || null : null,
        offset_days: i.rule === "offset_days" ? Number(i.days || 0) : null,
      };
      if (s.splitBy === "percent") return { ...base, percent: i.value };
      const paise = toPaise(i.value);
      if (!paise) throw new Error(`Enter an amount for "${base.label}"`);
      return { ...base, amount_paise: paise };
    });
  }
  return fee;
}

export function FeeEditor({ value: s, onChange, lockType }: { value: FeeState; onChange: (s: FeeState) => void; lockType?: boolean }) {
  const set = (patch: Partial<FeeState>) => onChange({ ...s, ...patch });
  const setInst = (n: number, patch: Partial<Installment>) =>
    set({ installments: s.installments.map((i, k) => (k === n ? { ...i, ...patch } : i)) });
  const total =
    s.splitBy === "percent"
      ? s.installments.reduce((a, i) => a + (Number(i.value) || 0), 0)
      : s.installments.reduce((a, i) => a + (toPaise(i.value) ?? 0), 0);
  const target = s.splitBy === "percent" ? 100 : toPaise(s.amount) ?? 0;

  return (
    <div className="space-y-5">
      {!lockType && (
        <fieldset>
          <legend className="mb-1.5 text-[13px] font-medium">How is this group charged?</legend>
          <div className="grid gap-2 sm:grid-cols-2">
            {(
              [
                ["fixed", "Fixed fee", "Same amount every month, or a course fee."],
                ["attendance", "By attendance", "A rate for every class the member attends."],
              ] as const
            ).map(([v, title, sub]) => (
              <button
                key={v}
                type="button"
                aria-pressed={s.type === v}
                onClick={() => set({ type: v })}
                className={cx(
                  "rounded-xl p-4 text-left transition-colors",
                  s.type === v ? "bg-band ring-2 ring-accent" : "bg-paper hover:bg-band",
                )}
              >
                <span className="block font-semibold">{title}</span>
                <span className="mt-0.5 block text-[13px] text-muted">{sub}</span>
              </button>
            ))}
          </div>
        </fieldset>
      )}

      {s.type === "attendance" ? (
        <Field label="Fee per class attended" className="max-w-[220px]">
          <AmountInput value={s.rate} onChange={(rate) => set({ rate })} placeholder="0.00" required />
        </Field>
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label={s.recurrence === "one_time" ? "Course fee" : "Fee"}>
              <AmountInput value={s.amount} onChange={(amount) => set({ amount })} placeholder="0.00" required />
            </Field>
            <Field label="Charged">
              <select className="input" value={s.recurrence} onChange={(e) => set({ recurrence: e.target.value as FeeState["recurrence"] })}>
                <option value="monthly">Every month</option>
                <option value="quarterly">Every 3 months</option>
                <option value="yearly">Every year</option>
                <option value="one_time">Once (course fee)</option>
              </select>
            </Field>
            {s.recurrence !== "one_time" && (
              <DayPicker label="Due on" value={[Number(s.dueDay)]} onChange={([d]) => set({ dueDay: String(d) })} />
            )}
          </div>

          {s.recurrence === "one_time" && (
            <div className="space-y-3">
              <label className="flex items-center gap-2.5">
                <input type="checkbox" className="h-4 w-4 accent-check" checked={s.split} onChange={(e) => set({ split: e.target.checked })} />
                Accept this in installments
              </label>
              {s.split && (
                <div className="space-y-3 rounded-xl bg-paper p-4">
                  <Segmented
                    label="Split by"
                    value={s.splitBy}
                    onChange={(splitBy) => set({ splitBy })}
                    options={[
                      { value: "percent", label: "Percentages" },
                      { value: "amount", label: "Amounts" },
                    ]}
                  />
                  {s.installments.map((inst, n) => (
                    <div key={n} className="grid items-end gap-2 sm:grid-cols-[1.3fr_0.8fr_1fr_0.9fr_auto]">
                      <Field label={n === 0 ? "Name" : " "}>
                        <input className="input" value={inst.label} onChange={(e) => setInst(n, { label: e.target.value })} aria-label={`Installment ${n + 1} name`} />
                      </Field>
                      <Field label={n === 0 ? (s.splitBy === "percent" ? "Share %" : "Amount") : " "}>
                        <input
                          className="input num"
                          inputMode="decimal"
                          value={inst.value}
                          onChange={(e) => setInst(n, { value: e.target.value })}
                          aria-label={`Installment ${n + 1} ${s.splitBy}`}
                        />
                      </Field>
                      <Field label={n === 0 ? "Due" : " "}>
                        <select className="input" value={inst.rule} onChange={(e) => setInst(n, { rule: e.target.value as Installment["rule"] })} aria-label={`Installment ${n + 1} due`}>
                          <option value="on_join">On joining</option>
                          <option value="offset_days">After joining</option>
                          <option value="fixed_date">On a date</option>
                        </select>
                      </Field>
                      <div>
                        {inst.rule === "fixed_date" && (
                          <input type="date" className="input" value={inst.date} onChange={(e) => setInst(n, { date: e.target.value })} aria-label={`Installment ${n + 1} date`} required />
                        )}
                        {inst.rule === "offset_days" && (
                          <input className="input num" inputMode="numeric" value={inst.days} onChange={(e) => setInst(n, { days: e.target.value })} aria-label={`Installment ${n + 1} days after joining`} placeholder="Days" required />
                        )}
                      </div>
                      <button
                        type="button"
                        className="btn btn-quiet btn-sm mb-1 text-muted"
                        disabled={s.installments.length <= 2}
                        onClick={() => set({ installments: s.installments.filter((_, k) => k !== n) })}
                      >
                        Remove
                      </button>
                    </div>
                  ))}
                  <div className="flex items-center justify-between pt-1">
                    <button
                      type="button"
                      className="btn btn-quiet btn-sm -ml-2.5"
                      disabled={s.installments.length >= 24}
                      onClick={() =>
                        set({ installments: [...s.installments, { label: `Installment ${s.installments.length + 1}`, value: "", rule: "offset_days", date: "", days: "" }] })
                      }
                    >
                      Add installment
                    </button>
                    <span className={cx("num text-[13px]", Math.abs(total - target) < 0.001 ? "text-muted" : "text-warn")}>
                      {s.splitBy === "percent" ? `${+total.toFixed(2)}% of 100%` : `${rupees(total)} of ${rupees(target) || "0"}`}
                    </span>
                  </div>
                </div>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}
