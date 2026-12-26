"use client";

import { useQuery } from "@tanstack/react-query";
import { Suspense, useState } from "react";
import { ExpenseDialog, ExpenseTabs, useCategories, useExpensePeriod } from "@/components/expenses";
import { MonthRangePicker, periodLabel } from "@/components/month-range";
import { Pager } from "@/components/pager";
import { Empty, Loading, Money, PageHeader } from "@/components/ui";
import { api, call, type Schemas } from "@/lib/api";
import { date, money } from "@/lib/format";
import { useBranchParam, useSession } from "@/lib/session";

const PAGE_SIZE = 50;

export default function ExpenseListPage() {
  return (
    <Suspense fallback={<Loading />}>
      <ExpenseList />
    </Suspense>
  );
}

function ExpenseList() {
  const branch = useBranchParam();
  const { branches } = useSession();
  const { url, period, query, setPeriod } = useExpensePeriod();
  const categories = useCategories();
  const category = url.get("category") ?? "";
  const page = Number(url.get("page") ?? 1);
  const [q, setQ] = useState(url.get("q") ?? "");
  const [open, setOpen] = useState<Schemas["ExpenseOut"] | "new" | null>(null);
  const params = {
    ...branch,
    ...query,
    category_id: category || undefined,
    q: url.get("q") || undefined,
    page,
    page_size: PAGE_SIZE,
  };
  const list = useQuery({
    queryKey: ["expenses", "list", params],
    queryFn: () => call(api.GET("/api/v1/expenses", { params: { query: params } })),
    placeholderData: (prev) => prev,
  });
  const showBranch = branches.length > 1 && !branch.branch_id;
  const when = period === "all" ? "all time" : periodLabel(period);

  return (
    <>
      <ExpenseTabs />
      <PageHeader
        title="Expense list"
        meta={
          list.data
            ? `${list.data.total} ${list.data.total === 1 ? "expense" : "expenses"} · ${money(list.data.total_paise)} · ${when}`
            : when
        }
      >
        <MonthRangePicker value={period} onChange={setPeriod} />
        <button className="btn btn-primary" onClick={() => setOpen("new")}>
          Add expense
        </button>
      </PageHeader>

      <section className="sheet p-2">
        <form
          className="flex flex-wrap items-center gap-3 px-3 pb-3 pt-3"
          onSubmit={(e) => {
            e.preventDefault();
            url.set({ q: q.trim() || null, page: null });
          }}
        >
          <select
            aria-label="Category"
            className="input w-full sm:w-56"
            value={category}
            onChange={(e) => url.set({ category: e.target.value || null, page: null })}
          >
            <option value="">All categories</option>
            {categories.data?.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
          <input
            type="search"
            className="input w-full sm:ml-auto sm:w-64"
            placeholder="Search title or description"
            aria-label="Search expenses"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              if (!e.target.value) url.set({ q: null, page: null });
            }}
          />
        </form>

        {list.isPending ? (
          <Loading />
        ) : list.isError ? (
          <Empty title="Couldn't load expenses">{list.error.message}</Empty>
        ) : list.data.items.length === 0 ? (
          <Empty title={params.q || category ? "No matches" : `No expenses in ${when}`}>
            {params.q || category ? "Try another search or category." : "Add one with the Add expense button."}
          </Empty>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="ledger">
                <thead>
                  <tr>
                    <th className="hidden sm:table-cell">Date</th>
                    <th>Expense</th>
                    <th className="hidden sm:table-cell">Category</th>
                    {showBranch && <th className="hidden md:table-cell">Branch</th>}
                    <th className="r">Amount</th>
                  </tr>
                </thead>
                <tbody>
                  {list.data.items.map((e) => (
                    <tr
                      key={e.id}
                      data-href
                      tabIndex={0}
                      onClick={() => setOpen(e)}
                      onKeyDown={(k) => k.key === "Enter" && setOpen(e)}
                    >
                      <td className="num hidden whitespace-nowrap text-muted sm:table-cell">{date(e.spent_on)}</td>
                      <td className="sm:min-w-[220px]">
                        <span className="block font-medium">{e.title}</span>
                        {/* Phones: date and category move under the title. */}
                        <span className="block text-[13px] text-muted sm:hidden">
                          {date(e.spent_on, { short: true })} · {e.category.name}
                        </span>
                        {e.description && <span className="line-clamp-1 block text-[13px] text-muted">{e.description}</span>}
                      </td>
                      <td className="hidden whitespace-nowrap sm:table-cell">{e.category.name}</td>
                      {showBranch && <td className="hidden whitespace-nowrap text-muted md:table-cell">{e.branch.name}</td>}
                      <td className="r">
                        <Money paise={e.amount_paise} className="font-medium" />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pager
              page={page}
              pageSize={PAGE_SIZE}
              total={list.data.total}
              onPage={(p) => url.set({ page: p > 1 ? String(p) : null })}
            />
          </>
        )}
      </section>

      {open && (
        <ExpenseDialog
          key={open === "new" ? "new" : open.id}
          expense={open === "new" ? null : open}
          onClose={() => setOpen(null)}
        />
      )}
    </>
  );
}
