"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { AmountInput, Dialog, DueStatus, ErrorNote, Field, Money, notify, useAction } from "@/components/ui";
import { api, call, download } from "@/lib/api";
import { date, phone, rupees, toPaise, todayIso } from "@/lib/format";

const MODES = [
  { value: "cash", label: "Cash" },
  { value: "upi_direct", label: "UPI" },
  { value: "bank_transfer", label: "Bank transfer" },
  { value: "cheque", label: "Cheque" },
] as const;
const MODE_LABEL: Record<string, string> = { online: "Online", ...Object.fromEntries(MODES.map((m) => [m.value, m.label])) };

export function DueDrawer({ dueId, onClose }: { dueId: string | null; onClose: () => void }) {
  const qc = useQueryClient();
  const due = useQuery({
    queryKey: ["due", dueId],
    queryFn: () => call(api.GET("/api/v1/dues/{due_id}", { params: { path: { due_id: dueId! } } })),
    enabled: !!dueId,
  });
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["due", dueId] });
    qc.invalidateQueries({ queryKey: ["dues"] });
    qc.invalidateQueries({ queryKey: ["dashboard"] });
    qc.invalidateQueries({ queryKey: ["members"] });
  };

  const act = useAction(async (kind: "send-link" | "remind" | "cancel") => {
    const path = { params: { path: { due_id: dueId! } } };
    if (kind === "send-link") await call(api.POST("/api/v1/dues/{due_id}/send-link", path));
    if (kind === "remind") await call(api.POST("/api/v1/dues/{due_id}/remind", path));
    if (kind === "cancel") await call(api.POST("/api/v1/dues/{due_id}/cancel", path));
    refresh();
    notify(kind === "cancel" ? "Due cancelled" : kind === "remind" ? "Reminder sent" : "Payment link sent");
  });
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [paying, setPaying] = useState(false);

  const d = due.data;
  const unpaid = d && (d.status === "pending" || d.status === "partial");
  const latestInvoice = d?.payments.findLast((p) => p.invoice)?.invoice;
  const getReceipt = (id: string) => download(`/invoices/${id}/pdf`).catch((e) => notify(e.message));

  return (
    <Dialog open={!!dueId} onClose={onClose} title={d?.payer.name ?? "Due"} drawer>
      {!d ? (
        <p className="text-faint">{due.isError ? due.error.message : "Loading…"}</p>
      ) : (
        <div className="space-y-7">
          <div>
            <p className="text-muted">
              {phone(d.payer.phone)}
              {d.group && <> · {d.group.name}</>}
            </p>
            <p className="mt-4 font-medium">{d.title}</p>
            <p className="text-[13px] text-muted">Due {date(d.due_date)}</p>
          </div>

          <dl className="grid grid-cols-3 gap-4">
            <div>
              <dt className="label">Amount</dt>
              <dd className="mt-1 text-[17px] font-semibold"><Money paise={d.amount_paise} /></dd>
            </div>
            <div>
              <dt className="label">Paid</dt>
              <dd className="mt-1 text-[17px] font-semibold"><Money paise={d.paid_paise} /></dd>
            </div>
            <div>
              <dt className="label">Status</dt>
              <dd className="mt-1 text-[15px]"><DueStatus status={d.status} overdue={d.is_overdue} /></dd>
            </div>
          </dl>

          {!unpaid && latestInvoice && (
            <div className="flex flex-wrap gap-2">
              <button className="btn btn-primary" onClick={() => getReceipt(latestInvoice.id)}>
                Download receipt
              </button>
            </div>
          )}
          {unpaid && !paying && (
            <div className="flex flex-wrap gap-2">
              <button className="btn btn-primary" onClick={() => setPaying(true)}>
                Record payment
              </button>
              <button className="btn btn-quiet" disabled={act.busy} onClick={() => act.run(d.link_sent_at ? "remind" : "send-link")}>
                {d.link_sent_at ? "Send reminder" : "Send payment link"}
              </button>
              {d.pay_url && (
                <button
                  className="btn btn-quiet"
                  onClick={() => navigator.clipboard.writeText(d.pay_url!).then(() => notify("Link copied"))}
                >
                  Copy link
                </button>
              )}
            </div>
          )}
          {paying && d && (
            <RecordPayment
              dueId={d.id}
              outstanding={d.outstanding_paise}
              onDone={() => {
                setPaying(false);
                refresh();
                notify("Payment recorded · receipt issued");
              }}
              onCancel={() => setPaying(false)}
            />
          )}
          <ErrorNote error={act.error} />

          {d.payments.length > 0 && (
            <section>
              <h3 className="mb-2 font-semibold">Payments</h3>
              <ul className="divide-y divide-rule">
                {d.payments.map((p) => (
                  <li key={p.id} className="flex items-center justify-between gap-3 py-3">
                    <span>
                      <Money paise={p.amount_paise} className="font-medium" />
                      <span className="block text-[13px] text-muted">
                        {MODE_LABEL[p.mode]} · {date(p.paid_on)}
                        {p.reference && <> · {p.reference}</>}
                      </span>
                    </span>
                    {p.invoice && (
                      <button
                        className="btn btn-quiet btn-sm h-auto flex-col items-end gap-0 py-1.5"
                        onClick={() => getReceipt(p.invoice!.id)}
                      >
                        <span className="text-accent">Download receipt</span>
                        <span className="text-[12px] font-normal text-muted">{p.invoice.number}</span>
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          )}

          {d.notifications.length > 0 && (
            <section>
              <h3 className="mb-2 font-semibold">WhatsApp</h3>
              <ul className="space-y-1.5 text-[13px]">
                {d.notifications.map((n) => (
                  <li key={n.id} className="flex justify-between gap-3">
                    <span>
                      {n.kind === "payment_link" ? "Payment link" : n.kind === "reminder" ? "Reminder" : "Receipt"}
                      <span className="text-muted"> · {date(n.created_at, { short: true })}</span>
                    </span>
                    <span className={n.status === "sent" ? "text-muted" : "text-warn"}>
                      {n.status === "sent" ? "Sent" : n.status === "skipped" ? "Skipped, no consent" : "Failed"}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {d.status === "pending" && (
            <div className="border-t border-rule pt-5">
              {confirmCancel ? (
                <div className="flex flex-wrap items-center gap-2">
                  <span className="mr-2 text-muted">Cancel this due? It can&apos;t be undone.</span>
                  <button className="btn btn-danger btn-sm" disabled={act.busy} onClick={() => act.run("cancel")}>
                    Yes, cancel it
                  </button>
                  <button className="btn btn-quiet btn-sm" onClick={() => setConfirmCancel(false)}>
                    Keep
                  </button>
                </div>
              ) : (
                <button className="btn btn-danger btn-sm -ml-2.5" onClick={() => setConfirmCancel(true)}>
                  Cancel due
                </button>
              )}
            </div>
          )}
        </div>
      )}
    </Dialog>
  );
}

function RecordPayment({
  dueId,
  outstanding,
  onDone,
  onCancel,
}: {
  dueId: string;
  outstanding: number;
  onDone: () => void;
  onCancel: () => void;
}) {
  const [amount, setAmount] = useState(rupees(outstanding));
  const [mode, setMode] = useState<(typeof MODES)[number]["value"]>("cash");
  const [paidOn, setPaidOn] = useState(todayIso());
  const [reference, setReference] = useState("");
  const [sendReceipt, setSendReceipt] = useState(true);
  const save = useAction(async () => {
    const amount_paise = toPaise(amount);
    if (!amount_paise) throw new Error("Enter a valid amount");
    await call(
      api.POST("/api/v1/dues/{due_id}/payments", {
        params: { path: { due_id: dueId } },
        body: { amount_paise, mode, paid_on: paidOn, reference: reference || null, send_receipt: sendReceipt },
      }),
    );
    onDone();
  });

  return (
    <form
      className="space-y-4 rounded-xl bg-paper p-4"
      onSubmit={(e) => {
        e.preventDefault();
        save.run();
      }}
    >
      <div className="grid grid-cols-2 gap-3">
        <Field label="Amount">
          <AmountInput value={amount} onChange={setAmount} required autoFocus />
        </Field>
        <Field label="Paid by">
          <select className="input" value={mode} onChange={(e) => setMode(e.target.value as typeof mode)}>
            {MODES.map((m) => (
              <option key={m.value} value={m.value}>
                {m.label}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Date">
          <input className="input" type="date" max={todayIso()} value={paidOn} onChange={(e) => setPaidOn(e.target.value)} required />
        </Field>
        <Field label="Reference" hint="UTR or cheque no.">
          <input className="input" value={reference} onChange={(e) => setReference(e.target.value)} maxLength={120} />
        </Field>
      </div>
      <label className="flex items-center gap-2.5 text-[13px]">
        <input type="checkbox" checked={sendReceipt} onChange={(e) => setSendReceipt(e.target.checked)} className="h-4 w-4 accent-check" />
        Send the receipt on WhatsApp
      </label>
      <ErrorNote error={save.error} />
      <div className="flex gap-2">
        <button className="btn btn-primary" disabled={save.busy}>
          {save.busy ? "Saving…" : "Save payment"}
        </button>
        <button type="button" className="btn btn-quiet" onClick={onCancel}>
          Back
        </button>
      </div>
    </form>
  );
}
