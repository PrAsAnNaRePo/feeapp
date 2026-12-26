"use client";

import { useQuery } from "@tanstack/react-query";
import { Suspense, useState } from "react";
import { Bars, type ExpenseBar, ExpenseDialog, ExpenseTabs, useExpensePeriod } from "@/components/expenses";
import { MonthRangePicker, periodLabel } from "@/components/month-range";
import { Empty, Loading, PageHeader, cx } from "@/components/ui";
import { api, call } from "@/lib/api";
import { date, money, monthLabel } from "@/lib/format";
import { useBranchParam, useSession } from "@/lib/session";

export default function ExpenseDashboardPage() {
  return (
    <Suspense fallback={<Loading />}>
      <ExpenseDashboard />
    </Suspense>
  );
}

function ExpenseDashboard() {
  const branch = useBranchParam();
  const { branches } = useSession();
  const { url, period, query, single, setPeriod } = useExpensePeriod();
  const [adding, setAdding] = useState(false);
  const summary = useQuery({
    queryKey: ["expenses", "summary", branch, query],
    queryFn: () => call(api.GET("/api/v1/expenses/summary", { params: { query: { ...branch, ...query } } })),
    placeholderData: (prev) => prev,
  });

  if (summary.isPending) return <Loading />;
  if (summary.isError) return <Empty title="Couldn't load expenses">{summary.error.message}</Empty>;
  const s = summary.data;
  const when = period === "all" ? "all time" : periodLabel(period);
  const within = single ? ` in ${periodLabel(period)}` : "";
  const periodQs = url.get("period") ? `period=${url.get("period")}` : "";
  const list = (extra: string) => `/expenses/list?${[periodQs, extra].filter(Boolean).join("&")}`;
  const biggest = s.categories[0];
  const sections: { title: string; rows: ExpenseBar[]; share?: boolean }[] = [
    {
      title: "By category",
      rows: s.categories.map((c) => ({
        key: c.id,
        label: c.name,
        paise: c.amount_paise,
        count: c.count,
        href: list(`category=${c.id}`),
      })),
    },
  ];
  if (branches.length > 1 && !branch.branch_id)
    sections.push({
      title: "By branch",
      rows: s.branches.map((b) => ({ key: b.id, label: b.name, paise: b.amount_paise, count: b.count })),
    });
  if (s.months.length > 1)
    sections.push({
      title: "Month by month",
      share: false,
      rows: s.months.map((m) => ({
        key: m.month,
        label: monthLabel(m.month.slice(0, 7)),
        paise: m.amount_paise,
        count: m.count,
        href: `/expenses/list?period=${m.month.slice(0, 7)}`,
      })),
    });

  return (
    <>
      <ExpenseTabs />
      <PageHeader
        title="Expense dashboard"
        meta={
          period === "all"
            ? `Everything up to ${date(s.range_to)}`
            : `${date(s.range_from, { short: s.range_from.slice(0, 4) === s.range_to.slice(0, 4) })} – ${date(s.range_to)}`
        }
      >
        <MonthRangePicker value={period} onChange={setPeriod} />
        <button className="btn btn-primary" onClick={() => setAdding(true)}>
          Add expense
        </button>
      </PageHeader>

      {s.count === 0 ? (
        <section className="sheet">
          <Empty title={`No expenses in ${when}`}>
            Add rent, salaries, bills and other spending to see where the money goes.
          </Empty>
        </section>
      ) : (
        <>
          <section className="sheet grid grid-cols-2 gap-x-6 gap-y-7 p-7 md:grid-cols-[1.4fr_1fr_1fr] md:items-end">
            <div className="col-span-2 md:col-span-1">
              <p className="label">Spent{within}</p>
              <p className="mt-2 text-[44px] font-semibold leading-none tracking-[-0.01em] text-ink">
                {money(s.total_paise, { short: true })}
              </p>
            </div>
            <div>
              <p className="label">Expenses</p>
              <p className="mt-2 text-[22px] font-semibold leading-none text-ink">{s.count.toLocaleString("en-IN")}</p>
            </div>
            <div className="min-w-0">
              <p className="label">Biggest category</p>
              <p className="mt-2 truncate text-[22px] font-semibold leading-none text-ink">{biggest.name}</p>
            </div>
          </section>

          <div className="mt-6 grid gap-6 xl:grid-cols-2">
            {sections.map((section, i) => (
              // An odd last card spans the row instead of leaving a gap beside it.
              <div
                key={section.title}
                className={cx("grid min-w-0", sections.length % 2 === 1 && i === sections.length - 1 && "xl:col-span-2")}
              >
                <Bars {...section} total={s.total_paise} />
              </div>
            ))}
          </div>
        </>
      )}

      {adding && <ExpenseDialog expense={null} onClose={() => setAdding(false)} />}
    </>
  );
}
