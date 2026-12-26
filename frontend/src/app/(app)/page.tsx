"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { Suspense } from "react";
import { Totals, TrendSection, useDashboard, withinLabel } from "@/components/dashboard-parts";
import { MonthRangePicker, periodLabel, periodParam } from "@/components/month-range";
import { Empty, Loading, Money, PageHeader } from "@/components/ui";
import { api, call } from "@/lib/api";
import { date } from "@/lib/format";
import { useBranchParam } from "@/lib/session";

export default function DashboardPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Dashboard />
    </Suspense>
  );
}

function Dashboard() {
  const branch = useBranchParam();
  const { url, period, allTime, single, views, by, setBy, dash } = useDashboard(branch);
  const overdue = useQuery({
    queryKey: ["dues", "overdue-preview", branch],
    queryFn: () =>
      call(api.GET("/api/v1/dues", { params: { query: { ...branch, status: "overdue", page_size: 6 } } })),
  });

  if (dash.isPending) return <Loading />;
  if (dash.isError) return <Empty title="Couldn't load the dashboard">{dash.error.message}</Empty>;
  const d = dash.data;
  const within = withinLabel(d, single);

  return (
    <>
      <PageHeader
        title="Dashboard"
        meta={allTime ? `Everything up to ${date(d.range_to)}` : `${date(d.range_from, { short: d.range_from.slice(0, 4) === d.range_to.slice(0, 4) })} – ${date(d.range_to)}`}
      >
        <MonthRangePicker value={period} onChange={(p) => url.set({ period: periodParam(p) })} />
      </PageHeader>

      <Totals d={d} within={within} />

      <div className="mt-6 grid gap-6 xl:grid-cols-[1.6fr_1fr]">
        <TrendSection d={d} views={views} by={by} onBy={setBy} />

        <section className="sheet min-w-0 p-6">
          <div className="mb-4 flex items-baseline justify-between">
            <h2 className="font-semibold">Overdue</h2>
            <Link href="/transactions?status=overdue" className="text-[13px] font-medium text-accent hover:text-accent-deep">
              View all
            </Link>
          </div>
          {overdue.data?.items.length ? (
            <ul className="-mx-2">
              {overdue.data.items.map((due) => (
                <li key={due.id}>
                  <Link href={`/transactions?due=${due.id}`} className="flex items-center justify-between gap-4 rounded-md px-2 py-2.5 hover:bg-band">
                    <span className="min-w-0">
                      <span className="block truncate font-medium">{due.payer.name}</span>
                      <span className="block truncate text-[13px] text-muted">
                        {due.title} · due {date(due.due_date, { short: true })}
                      </span>
                    </span>
                    <Money paise={due.outstanding_paise} className="font-medium" />
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <p className="py-8 text-center text-muted">{overdue.isPending ? "Loading…" : "Nothing overdue."}</p>
          )}
        </section>
      </div>

      <section className="sheet mt-6 p-2">
        <h2 className="px-4 pb-1 pt-4 font-semibold">{single ? `Groups${within}` : `Groups, ${allTime ? "all time" : periodLabel(period)}`}</h2>
        {d.groups.length ? (
          <div className="overflow-x-auto">
            <table className="ledger">
              <thead>
                <tr>
                  <th>Group</th>
                  <th className="r">Members</th>
                  <th className="r">Billed</th>
                  <th className="r">Collected</th>
                  <th className="r">Outstanding</th>
                  <th className="w-[180px]">Collection</th>
                </tr>
              </thead>
              <tbody>
                {d.groups.map((g) => {
                  const rate = g.billed_paise ? Math.min(1, g.collected_paise / g.billed_paise) : null;
                  return (
                    <tr key={g.group.id}>
                      <td className="whitespace-nowrap">
                        <Link href={`/groups/${g.group.id}`} className="font-medium hover:text-accent">
                          {g.group.name}
                        </Link>
                      </td>
                      <td className="r">{g.members}</td>
                      <td className="r"><Money paise={g.billed_paise} /></td>
                      <td className="r"><Money paise={g.collected_paise} /></td>
                      <td className="r"><Money paise={g.outstanding_paise} /></td>
                      <td>
                        {rate == null ? (
                          <span className="text-faint">Nothing billed</span>
                        ) : (
                          <span className="flex items-center gap-3">
                            <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-[#d5e0d6]">
                              <span className="block h-full rounded-full bg-[#2c6a4c]" style={{ width: `${rate * 100}%` }} />
                            </span>
                            <span className="num w-10 text-right text-[13px] text-muted">{Math.round(rate * 100)}%</span>
                          </span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty title="No groups yet">
            <Link href="/groups/new" className="font-medium text-accent">Create your first group</Link> to start billing.
          </Empty>
        )}
      </section>
    </>
  );
}
