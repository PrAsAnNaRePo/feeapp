"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Suspense, useState } from "react";
import { MonthRangePicker, periodLabel } from "@/components/month-range";
import { Bars } from "@/components/expenses";
import { CenterDialog, SubStatus, usePlatformPeriod } from "@/components/platform";
import { Empty, Loading, Money, PageHeader, Segmented } from "@/components/ui";
import { api, call, type Schemas } from "@/lib/api";
import { date, money, phone } from "@/lib/format";
import { useUrlState } from "@/lib/url-state";

type Filter = "all" | "active" | "overdue" | "suspended";

export default function CentersPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Centers />
    </Suspense>
  );
}

function Centers() {
  const router = useRouter();
  const url = useUrlState();
  const filter = (url.get("show") ?? "all") as Filter;
  const [q, setQ] = useState("");
  const [adding, setAdding] = useState(false);
  const { period, query, within, qs, setPeriod } = usePlatformPeriod();
  const data = useQuery({
    queryKey: ["platform", "centers", query],
    queryFn: () => call(api.GET("/api/v1/platform/centers", { params: { query } })),
    placeholderData: (prev) => prev,
  });

  if (data.isPending) return <Loading />;
  if (data.isError) return <Empty title="Couldn't load centers">{data.error.message}</Empty>;

  const { totals, centers } = data.data;
  const needle = q.trim().toLowerCase();
  const shown = centers.filter(
    (c) =>
      (filter === "all" || c.status === filter) &&
      (!needle || [c.name, c.owner_name, c.owner_email, c.contact_phone ?? ""].some((s) => s.toLowerCase().includes(needle))),
  );
  const count = (n: number) => (n ? ` ${n}` : "");

  return (
    <>
      <PageHeader
        title="Centers"
        meta={`${totals.centers} ${totals.centers === 1 ? "center" : "centers"} · ${totals.students.toLocaleString("en-IN")} students${
          totals.new_centers && period !== "all" ? ` · ${totals.new_centers} added${within}` : ""
        }`}
      >
        <MonthRangePicker value={period} onChange={setPeriod} />
        <button className="btn btn-primary" onClick={() => setAdding(true)}>
          Add center
        </button>
      </PageHeader>

      <section className="sheet mb-6 grid grid-cols-2 gap-x-6 gap-y-7 p-7 md:grid-cols-[1.4fr_1fr_1fr] md:items-end xl:grid-cols-[1.4fr_1fr_1fr_1fr_1fr]">
        <div className="col-span-2 md:col-span-1">
          <p className="label">Expected each month</p>
          <p className="mt-2 text-[44px] font-semibold leading-none tracking-[-0.01em] text-ink">
            {money(totals.monthly_revenue_paise, { short: true })}
          </p>
        </div>
        <Figure label={`Received${within}`} value={money(totals.received_paise, { short: true })} />
        <Figure label="Overdue centers" value={String(totals.overdue)} tone={totals.overdue ? "text-warn" : undefined} />
        <Figure label={`Fees collected${within}`} value={money(totals.collected_paise, { short: true })} />
        <Figure label={`WhatsApp messages${within}`} value={totals.messages.toLocaleString("en-IN")} />
      </section>

      <section className="sheet p-2">
        <div className="flex flex-wrap items-center gap-3 px-3 pb-3 pt-3">
          <Segmented<Filter>
            label="Show"
            value={filter}
            onChange={(v) => url.set({ show: v === "all" ? null : v })}
            options={[
              { value: "all", label: `All${count(totals.centers)}` },
              { value: "active", label: `Active${count(totals.active)}` },
              { value: "overdue", label: `Overdue${count(totals.overdue)}` },
              { value: "suspended", label: `Suspended${count(totals.suspended)}` },
            ]}
          />
          <input
            type="search"
            className="input w-full sm:ml-auto sm:w-64"
            placeholder="Search name, email or phone"
            aria-label="Search centers"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
        </div>
        {shown.length === 0 ? (
          <Empty title={centers.length ? "No matches" : "No centers yet"}>
            {centers.length ? "Try another search or filter." : "Add the first center and share its login with the owner."}
          </Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="ledger">
              <thead>
                <tr>
                  <th>Center</th>
                  <th>Subscription</th>
                  <th>Next due</th>
                  <th className="r">Price</th>
                  <th className="r">Students</th>
                  <th className="r">Fees collected</th>
                  <th className="r">Spent</th>
                  <th className="r">Parents owe</th>
                  <th className="r">Messages</th>
                  <th>Last active</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((c) => {
                  const href = `/platform/centers/${c.id}${qs}`;
                  const go = () => router.push(href);
                  return (
                    <tr key={c.id} data-href tabIndex={0} onClick={go} onKeyDown={(e) => e.key === "Enter" && go()}>
                      <td className="min-w-[200px]">
                        <Link href={href} className="block font-medium" onClick={(e) => e.stopPropagation()}>
                          {c.name}
                        </Link>
                        <span className="block text-[13px] text-muted">
                          {c.owner_name}
                          {c.contact_phone && <span className="num"> · {phone(c.contact_phone)}</span>}
                        </span>
                      </td>
                      <td className="whitespace-nowrap">
                        <SubStatus c={c} />
                      </td>
                      <td className="whitespace-nowrap text-muted">{date(c.next_due_on)}</td>
                      <td className="r">
                        <Money paise={c.price_paise} />
                      </td>
                      <td className="r num">{c.students.toLocaleString("en-IN")}</td>
                      <td className="r">
                        <Money paise={c.collected_paise} className={c.collected_paise ? undefined : "text-faint"} />
                      </td>
                      <td className="r">
                        <Money paise={c.expenses_paise} className={c.expenses_paise ? "text-muted" : "text-faint"} />
                      </td>
                      <td className="r">
                        <Money paise={c.outstanding_paise} className={c.outstanding_paise ? "text-muted" : "text-faint"} />
                      </td>
                      <td className="r num">{c.messages.toLocaleString("en-IN")}</td>
                      <td className="whitespace-nowrap text-muted">{c.last_active_at ? date(c.last_active_at) : "Never"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <p className="mt-3 px-1 text-[12px] text-faint">
        Fees collected, spending and messages cover {period === "all" ? "all time" : periodLabel(period)}. Subscription, students
        and what parents owe are as of today.
      </p>

      <Spending totals={totals} categories={data.data.expense_categories} centers={centers} within={within} qs={qs} />

      {adding && <CenterDialog center={null} onClose={() => setAdding(false)} />}
    </>
  );
}

function Figure({ label, value, tone }: { label: string; value: string; tone?: string }) {
  return (
    <div>
      <p className="label">{label}</p>
      <p className={`mt-2 text-[22px] font-semibold leading-none ${tone ?? "text-ink"}`}>{value}</p>
    </div>
  );
}

/** Every center's own expenses in the period: the total, and the split by category and center. */
function Spending({
  totals,
  categories,
  centers,
  within,
  qs,
}: {
  totals: Schemas["PlatformTotals"];
  categories: Schemas["ExpenseSplit"][];
  centers: Schemas["CenterRow"][];
  within: string;
  qs: string;
}) {
  const count = centers.reduce((n, c) => n + c.expense_count, 0);
  const spenders = centers.filter((c) => c.expenses_paise > 0).sort((a, b) => b.expenses_paise - a.expenses_paise);
  return (
    <section className="mt-10">
      <h2 className="mb-3 px-1 font-semibold">
        Centers&apos; spending{within}
        {count > 0 && (
          <span className="font-normal text-muted">
            {" "}
            · {money(totals.expenses_paise)} across {count} {count === 1 ? "expense" : "expenses"} at {spenders.length}{" "}
            {spenders.length === 1 ? "center" : "centers"}
          </span>
        )}
      </h2>
      {count === 0 ? (
        <section className="sheet">
          <Empty title={`No expenses recorded${within}`}>What centers spend shows up here once they add expenses.</Empty>
        </section>
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          <Bars
            title="By category"
            total={totals.expenses_paise}
            rows={categories.map((c) => ({ key: c.name, label: c.name, paise: c.amount_paise, count: c.count }))}
          />
          <Bars
            title="By center"
            total={totals.expenses_paise}
            rows={spenders.map((c) => ({
              key: c.id,
              label: c.name,
              paise: c.expenses_paise,
              count: c.expense_count,
              href: `/platform/centers/${c.id}${qs}`,
            }))}
          />
        </div>
      )}
    </section>
  );
}
