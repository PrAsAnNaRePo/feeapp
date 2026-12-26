"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { Empty, Field, Loading, Money, PageHeader, Segmented } from "@/components/ui";
import { api, call } from "@/lib/api";
import { downloadCsv, rupeeCell } from "@/lib/csv";
import { date, phone, todayIso } from "@/lib/format";
import { useBranchParam } from "@/lib/session";

type GroupBy = "month" | "group" | "mode" | "day";

function startOfFy(): string {
  const d = new Date();
  const y = d.getMonth() >= 3 ? d.getFullYear() : d.getFullYear() - 1;
  return `${y}-04-01`;
}

export default function ReportsPage() {
  const branch = useBranchParam();
  const [from, setFrom] = useState(startOfFy());
  const [to, setTo] = useState(todayIso());
  const [groupBy, setGroupBy] = useState<GroupBy>("month");

  const collections = useQuery({
    queryKey: ["report-collections", branch, from, to, groupBy],
    queryFn: () =>
      call(
        api.GET("/api/v1/reports/collections", {
          params: {
            query: {
              ...branch,
              range_from: from,
              range_to: to,
              group_by: groupBy,
            },
          },
        }),
      ),
    enabled: !!from && !!to && from <= to,
  });
  const defaulters = useQuery({
    queryKey: ["report-defaulters", branch],
    queryFn: () => call(api.GET("/api/v1/reports/defaulters", { params: { query: branch } })),
  });
  const max = Math.max(1, ...(collections.data?.rows.map((r) => r.amount_paise) ?? [1]));
  const byLabel = groupBy === "mode" ? "Payment mode" : groupBy === "group" ? "Group" : groupBy === "day" ? "Day" : "Month";

  // Exports are exactly what each section shows (same dates, same grouping).
  const exportCollections = () =>
    collections.data &&
    downloadCsv(
      `money-received-${from}-to-${to}-by-${groupBy}.csv`,
      [byLabel, "Payments", "Amount (Rs)"],
      [
        ...collections.data.rows.map((r) => [r.label, r.payments, rupeeCell(r.amount_paise)]),
        ["Total", collections.data.rows.reduce((a, r) => a + r.payments, 0), rupeeCell(collections.data.total_paise)],
      ],
    );
  const exportOverdue = () =>
    defaulters.data &&
    downloadCsv(
      `overdue-${todayIso()}.csv`,
      ["Name", "Phone", "Oldest due", "Days overdue", "Overdue fees", "Overdue (Rs)"],
      defaulters.data.map((d) => [
        d.name,
        phone(d.guardian_phone ?? d.phone),
        d.oldest_due_date,
        d.days_overdue,
        d.overdue_dues,
        rupeeCell(d.overdue_paise),
      ]),
    );

  return (
    <>
      <PageHeader title="Reports" />

      <section className="sheet p-6">
        <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
          <div>
            <h2 className="font-semibold">Money received</h2>
            {collections.data && (
              <p className="mt-1 text-[28px] font-semibold leading-none">
                <Money paise={collections.data.total_paise} />
              </p>
            )}
          </div>
          <div className="flex flex-wrap items-end gap-3">
            <Field label="From">
              <input type="date" className="input" value={from} max={to} onChange={(e) => setFrom(e.target.value)} />
            </Field>
            <Field label="To">
              <input type="date" className="input" value={to} min={from} onChange={(e) => setTo(e.target.value)} />
            </Field>
          </div>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Segmented
            label="Group by"
            value={groupBy}
            onChange={setGroupBy}
            options={[
              { value: "month", label: "Month" },
              { value: "group", label: "Group" },
              { value: "mode", label: "Payment mode" },
              { value: "day", label: "Day" },
            ]}
          />
          <button className="btn btn-quiet" disabled={!collections.data?.rows.length} onClick={exportCollections}>
            Export CSV
          </button>
        </div>
        {collections.isPending ? (
          <Loading />
        ) : !collections.data?.rows.length ? (
          <Empty title="No payments in this period" />
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="ledger">
              <thead>
                <tr>
                  <th>{byLabel}</th>
                  <th className="r">Payments</th>
                  <th className="r">Amount</th>
                  <th className="w-[35%]">
                    <span className="sr-only">Share</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {collections.data.rows.map((r) => (
                  <tr key={r.key}>
                    <td className="font-medium">{r.label}</td>
                    <td className="r">{r.payments}</td>
                    <td className="r">
                      <Money paise={r.amount_paise} />
                    </td>
                    <td>
                      <span className="block h-1.5 rounded-r-[3px] bg-[#2c6a4c]" style={{ width: `${(r.amount_paise / max) * 100}%` }} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="sheet mt-6 p-2">
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 pb-1 pt-4">
          <h2 className="font-semibold">Overdue, by person</h2>
          {defaulters.data && defaulters.data.length > 0 && (
            <span className="flex items-center gap-4">
              <span className="text-muted">
                <Money paise={defaulters.data.reduce((a, d) => a + d.overdue_paise, 0)} className="font-medium text-warn" /> across{" "}
                {defaulters.data.length}
              </span>
              <button className="btn btn-quiet" onClick={exportOverdue}>
                Export CSV
              </button>
            </span>
          )}
        </div>
        {defaulters.isPending ? (
          <Loading />
        ) : !defaulters.data?.length ? (
          <Empty title="No one is overdue" />
        ) : (
          <div className="overflow-x-auto">
            <table className="ledger">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Contact</th>
                  <th>Oldest due</th>
                  <th className="r">Fees</th>
                  <th className="r">Overdue</th>
                </tr>
              </thead>
              <tbody>
                {defaulters.data.map((d) => (
                  <tr key={d.member_id ?? d.phone}>
                    <td>
                      {d.member_id ? (
                        <Link href={`/transactions?member=${d.member_id}&status=overdue`} className="font-medium hover:text-accent">
                          {d.name}
                        </Link>
                      ) : (
                        <span className="font-medium">{d.name}</span>
                      )}
                    </td>
                    <td className="num">{phone(d.guardian_phone ?? d.phone)}</td>
                    <td>
                      {date(d.oldest_due_date, { short: true })} <span className="text-muted">· {d.days_overdue} {d.days_overdue === 1 ? "day" : "days"}</span>
                    </td>
                    <td className="r">{d.overdue_dues}</td>
                    <td className="r">
                      <Money paise={d.overdue_paise} className="font-medium text-warn" />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
