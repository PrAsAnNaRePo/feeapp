"use client";

import type { Schemas } from "@/lib/api";
import { date, money } from "@/lib/format";

/** The due, drawn as a receipt. Shared by the pay page and the done page. */
export function Receipt({ due, children }: { due: Schemas["PublicDue"]; children?: React.ReactNode }) {
  return (
    <div className="receipt-wrap">
      <div className="receipt px-7 pt-7">
        <p className="display text-[24px] leading-tight text-accent">{due.center_name}</p>
        <p className="text-[13px] text-muted">{due.branch_name}</p>

        <dl className="mt-7 space-y-3">
          <Row label="For">{due.payer_name}</Row>
          <Row label="Fee">{due.title}</Row>
          <Row label="Due">{date(due.due_date)}</Row>
          {due.paid_paise > 0 && due.status !== "paid" && <Row label="Already paid">{money(due.paid_paise)}</Row>}
        </dl>

        <div className="mt-6 flex items-baseline justify-between gap-4 border-t border-dashed border-rule pt-5">
          <span className="text-muted">{due.status === "paid" ? "Paid" : "To pay"}</span>
          <span className="text-[30px] font-semibold leading-none">
            {money(due.status === "paid" ? due.amount_paise : due.outstanding_paise)}
          </span>
        </div>
        {children}
      </div>
    </div>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-6">
      <dt className="text-muted">{label}</dt>
      <dd className="text-right font-medium">{children}</dd>
    </div>
  );
}
