"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import { type Period, parsePeriod, periodDates, periodParam } from "@/components/month-range";
import { AmountInput, Dialog, ErrorNote, Field, Loading, Segmented, cx, notify, useAction } from "@/components/ui";
import { api, call, type Schemas } from "@/lib/api";
import { money, rupees, toPaise, todayIso } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useUrlState } from "@/lib/url-state";

type Expense = Schemas["ExpenseOut"];

/** The period in the URL (?period), shared by the expense dashboard and list. */
export function useExpensePeriod() {
  const url = useUrlState();
  const period: Period = parsePeriod(url.get("period"));
  const query = period === "all" ? { range_from: "2000-01-01" } : periodDates(period);
  const single = period !== "all" && period.from === period.to;
  const setPeriod = (p: Period) => url.set({ period: periodParam(p), page: null });
  // Keeps the period when moving between the dashboard and the list.
  const qs = url.get("period") ? `?period=${url.get("period")}` : "";
  return { url, period, query, single, setPeriod, qs };
}

export function useCategories() {
  return useQuery({ queryKey: ["expense-categories"], queryFn: () => call(api.GET("/api/v1/expense-categories")) });
}

/** Phones: the sidebar shows one "Expenses" item, so the pages switch between themselves. */
export function ExpenseTabs() {
  const pathname = usePathname();
  const router = useRouter();
  const { qs } = useExpensePeriod();
  return (
    <div className="mb-5 lg:hidden">
      <Segmented
        label="Expenses"
        value={pathname === "/expenses/list" ? "list" : "dashboard"}
        onChange={(v) => router.push((v === "list" ? "/expenses/list" : "/expenses") + qs)}
        options={[
          { value: "dashboard", label: "Dashboard" },
          { value: "list", label: "Expense list" },
        ]}
      />
    </div>
  );
}

/** Add an expense, or view, edit and delete one. */
export function ExpenseDialog({ expense, onClose }: { expense: Expense | null; onClose: () => void }) {
  const qc = useQueryClient();
  const { branches, workingBranch } = useSession();
  const categories = useCategories();
  const [form, setForm] = useState({
    title: expense?.title ?? "",
    amount: expense ? rupees(expense.amount_paise) : "",
    spent_on: expense?.spent_on ?? todayIso(),
    category_id: expense?.category.id ?? "",
    branch_id: expense?.branch.id ?? workingBranch.id,
    description: expense?.description ?? "",
  });
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });
  const [confirmDelete, setConfirmDelete] = useState(false);

  const done = (message: string) => {
    qc.invalidateQueries({ queryKey: ["expenses"] });
    qc.invalidateQueries({ queryKey: ["expense-categories"] }); // "in use" counts
    notify(message);
    onClose();
  };
  const save = useAction(async () => {
    const amount_paise = toPaise(form.amount);
    if (!amount_paise) throw new Error("Enter the amount spent.");
    const body = { ...form, amount_paise, description: form.description.trim() || null };
    if (expense) {
      await call(api.PATCH("/api/v1/expenses/{expense_id}", { params: { path: { expense_id: expense.id } }, body }));
      done("Expense saved");
    } else {
      await call(api.POST("/api/v1/expenses", { body }));
      done("Expense added");
    }
  });
  const remove = useAction(async () => {
    await call(api.DELETE("/api/v1/expenses/{expense_id}", { params: { path: { expense_id: expense!.id } } }));
    done("Expense deleted");
  });

  return (
    <Dialog open onClose={onClose} title={expense ? "Expense" : "Add expense"}>
      <form
        className="grid gap-4 sm:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault();
          save.run();
        }}
      >
        <Field label="Title" className="sm:col-span-2">
          <input
            className="input"
            required
            maxLength={120}
            value={form.title}
            onChange={set("title")}
            autoFocus={!expense}
            placeholder="e.g. Hall rent for August"
          />
        </Field>
        <Field label="Amount">
          <AmountInput required value={form.amount} onChange={(v) => setForm({ ...form, amount: v })} />
        </Field>
        <Field label="Date">
          <input className="input num" type="date" required max={todayIso()} value={form.spent_on} onChange={set("spent_on")} />
        </Field>
        <Field
          label="Category"
          className={branches.length > 1 ? undefined : "sm:col-span-2"}
          hint={
            <Link href="/settings?tab=expenses" className="font-medium text-accent hover:text-ink">
              Edit categories
            </Link>
          }
        >
          <select className="input" required value={form.category_id} onChange={set("category_id")}>
            <option value="">{categories.isPending ? "Loading…" : "Choose"}</option>
            {categories.data?.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </Field>
        {branches.length > 1 && (
          <Field label="Branch">
            <select className="input" required value={form.branch_id} onChange={set("branch_id")}>
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </select>
          </Field>
        )}
        <Field label="Description (optional)" className="sm:col-span-2">
          <textarea className="input min-h-[88px] py-2" maxLength={1000} value={form.description} onChange={set("description")} />
        </Field>

        <div className="sm:col-span-2">
          <ErrorNote error={save.error ?? remove.error} />
        </div>
        <div className="flex flex-wrap items-center gap-2 sm:col-span-2">
          <button className="btn btn-primary" disabled={save.busy || remove.busy}>
            {save.busy ? "Saving…" : expense ? "Save" : "Add expense"}
          </button>
          {expense &&
            (confirmDelete ? (
              <span className="ml-auto flex items-center gap-2 text-[13px]">
                <span className="text-muted">Delete this expense?</span>
                <button
                  type="button"
                  className="btn btn-quiet btn-sm text-warn"
                  disabled={remove.busy}
                  onClick={() => remove.run()}
                >
                  {remove.busy ? "Deleting…" : "Yes, delete"}
                </button>
                <button type="button" className="btn btn-quiet btn-sm" onClick={() => setConfirmDelete(false)}>
                  Keep
                </button>
              </span>
            ) : (
              <button
                type="button"
                className="btn btn-quiet btn-sm ml-auto text-muted hover:text-warn"
                onClick={() => setConfirmDelete(true)}
              >
                Delete
              </button>
            ))}
        </div>
      </form>
    </Dialog>
  );
}

/** Settings → Expense categories. One in use can be renamed but not removed. */
export function ExpenseCategories() {
  const qc = useQueryClient();
  const categories = useCategories();
  const [name, setName] = useState("");
  const [editing, setEditing] = useState<{ id: string; name: string } | null>(null);
  const refresh = (data: Schemas["CategoryOut"][]) => qc.setQueryData(["expense-categories"], data);
  const add = useAction(async () => {
    refresh(await call(api.POST("/api/v1/expense-categories", { body: { name } })));
    setName("");
    notify("Category added");
  });
  const rename = useAction(async () => {
    if (!editing) return;
    refresh(
      await call(
        api.PATCH("/api/v1/expense-categories/{category_id}", {
          params: { path: { category_id: editing.id } },
          body: { name: editing.name },
        }),
      ),
    );
    setEditing(null);
    qc.invalidateQueries({ queryKey: ["expenses"] });
  });
  const remove = useAction(async (id: string) => {
    await call(api.DELETE("/api/v1/expense-categories/{category_id}", { params: { path: { category_id: id } } }));
    qc.invalidateQueries({ queryKey: ["expense-categories"] });
  });

  return (
    <section className="sheet p-7">
      <p className="mb-5 text-muted">Every expense is filed under one of these.</p>
      {categories.isPending ? (
        <Loading />
      ) : (
        <ul className="mb-6 divide-y divide-rule">
          {categories.data?.map((c) =>
            editing?.id === c.id ? (
              <li key={c.id} className="py-2.5">
                <form
                  className="flex flex-wrap items-center gap-2"
                  onSubmit={(e) => {
                    e.preventDefault();
                    rename.run();
                  }}
                >
                  <input
                    className="input min-w-0 flex-1"
                    aria-label="Category name"
                    required
                    maxLength={60}
                    autoFocus
                    value={editing.name}
                    onChange={(e) => setEditing({ ...editing, name: e.target.value })}
                  />
                  <button className="btn btn-primary btn-sm" disabled={rename.busy}>
                    Save
                  </button>
                  <button type="button" className="btn btn-quiet btn-sm" onClick={() => setEditing(null)}>
                    Cancel
                  </button>
                </form>
              </li>
            ) : (
              <li key={c.id} className="flex items-center justify-between gap-3 py-2.5">
                <span className="min-w-0">
                  <span className="font-medium">{c.name}</span>
                  {c.expenses > 0 && (
                    <span className="text-muted">
                      {" "}
                      · {c.expenses} expense{c.expenses === 1 ? "" : "s"}
                    </span>
                  )}
                </span>
                <span className="flex shrink-0 gap-1">
                  <button className="btn btn-quiet btn-sm" onClick={() => setEditing({ id: c.id, name: c.name })}>
                    Rename
                  </button>
                  {/* In use: the slot stays (keeps Rename lined up) but there's nothing to press. */}
                  <button
                    className={cx("btn btn-quiet btn-sm text-muted", c.expenses > 0 && "invisible")}
                    disabled={remove.busy || c.expenses > 0}
                    aria-hidden={c.expenses > 0}
                    tabIndex={c.expenses > 0 ? -1 : undefined}
                    onClick={() => remove.run(c.id)}
                  >
                    Remove
                  </button>
                </span>
              </li>
            ),
          )}
        </ul>
      )}
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          add.run();
        }}
      >
        <Field label="New category" className="min-w-[200px] flex-1">
          <input className="input" required maxLength={60} value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <button className="btn btn-primary" disabled={add.busy}>
          Add
        </button>
      </form>
      <div className="mt-3">
        <ErrorNote error={add.error ?? rename.error ?? remove.error} />
      </div>
    </section>
  );
}

export type ExpenseBar = { key: string; label: string; paise: number; count: number; href?: string };

/** Ranked bars, longest = the biggest row; a row with an href opens the matching expenses. */
export function Bars({
  title,
  rows,
  total,
  share = true,
}: {
  title: string;
  rows: ExpenseBar[];
  total: number;
  share?: boolean;
}) {
  const max = Math.max(...rows.map((r) => r.paise), 1);
  return (
    <section className="sheet min-w-0 p-6">
      <h2 className="mb-3 font-semibold">{title}</h2>
      {/* One grid for all rows (subgrid), so every bar starts and ends at the same place. */}
      <ul
        className={cx(
          "-mx-2 grid gap-x-4",
          share ? "grid-cols-[minmax(0,10rem)_1fr_auto_auto]" : "grid-cols-[minmax(0,10rem)_1fr_auto]",
        )}
      >
        {rows.map((r) => {
          const Row = r.href ? Link : "div";
          return (
            <li key={r.key} className="col-span-full grid grid-cols-subgrid">
              <Row
                href={r.href ?? ""}
                className={cx(
                  "col-span-full grid grid-cols-subgrid items-center rounded-md px-2 py-2",
                  r.href && "hover:bg-band",
                )}
                title={`${r.label}: ${money(r.paise)} across ${r.count} ${r.count === 1 ? "expense" : "expenses"}`}
              >
                <span className="truncate">{r.label}</span>
                <span className="h-1.5 overflow-hidden rounded-full bg-[#d5e0d6]">
                  {r.paise > 0 && (
                    <span className="block h-full rounded-full bg-[#2c6a4c]" style={{ width: `${(r.paise / max) * 100}%` }} />
                  )}
                </span>
                <span className={cx("num text-right", r.paise ? "font-medium" : "text-faint")}>
                  {money(r.paise, { short: true })}
                </span>
                {share && <span className="num text-right text-[13px] text-muted">{Math.round((r.paise / total) * 100)}%</span>}
              </Row>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
