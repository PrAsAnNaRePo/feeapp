"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { use, useState } from "react";
import {
  type Center,
  CenterDialog,
  MODE_LABEL,
  PaymentDialog,
  RemovePaymentDialog,
  SubStatus,
  SuspendDialog,
  daysSince,
  usePlatformPeriod,
} from "@/components/platform";
import { Bars } from "@/components/expenses";
import { MonthRangePicker } from "@/components/month-range";
import { Empty, Loading, Money, PageHeader, notify, useAction } from "@/components/ui";
import { api, call } from "@/lib/api";
import { date, money, monthLabel, phone } from "@/lib/format";

type Open = "edit" | "pay" | "suspend" | { remove: Center["payments"][number] } | null;

export default function CenterPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { query, qs } = usePlatformPeriod();
  const center = useQuery({
    queryKey: ["platform", "center", id, query],
    queryFn: () => call(api.GET("/api/v1/platform/centers/{center_id}", { params: { path: { center_id: id }, query } })),
    // Keep the page steady while another period loads, but never show another center.
    placeholderData: (prev, prevQuery) => (prevQuery?.queryKey[2] === id ? prev : undefined),
  });
  const [open, setOpen] = useState<Open>(null);
  const reactivate = useReactivate(id);

  if (center.isPending) return <Loading />;
  if (center.isError) return <Empty title="Couldn't load this center">{center.error.message}</Empty>;
  const c = center.data;
  const suspended = c.status === "suspended";

  return (
    <>
      <PageHeader
        title={c.name}
        meta={
          <>
            <Link href={`/platform${qs}`} className="font-medium text-ink hover:text-accent">
              Centers
            </Link>{" "}
            · {c.owner_name} · {c.owner_email}
            {c.contact_phone && (
              <>
                {" "}
                ·{" "}
                <a href={`tel:${c.contact_phone}`} className="num hover:text-ink">
                  {phone(c.contact_phone)}
                </a>
              </>
            )}{" "}
            · Added {date(c.created_at)}
          </>
        }
      >
        <button className="btn btn-quiet" onClick={() => setOpen("edit")}>
          Edit
        </button>
        {suspended ? (
          <button className="btn btn-quiet" disabled={reactivate.busy} onClick={() => reactivate.run()}>
            {reactivate.busy ? "Reactivating…" : "Reactivate"}
          </button>
        ) : (
          <button className="btn btn-danger" onClick={() => setOpen("suspend")}>
            Suspend
          </button>
        )}
        <button className="btn btn-primary" onClick={() => setOpen("pay")}>
          Record payment
        </button>
      </PageHeader>

      <div className="space-y-6">
        <Subscription c={c} />
        <Today c={c} />
        <Activity c={c} />
        <Expenses c={c} />
        <div className="grid gap-6 lg:grid-cols-2">
          <Branches c={c} />
          <People c={c} />
        </div>
        <Payments c={c} onRemove={(p) => setOpen({ remove: p })} />
      </div>

      {open === "edit" && <CenterDialog center={c} onClose={() => setOpen(null)} />}
      {open === "pay" && <PaymentDialog center={c} onClose={() => setOpen(null)} />}
      {open === "suspend" && <SuspendDialog center={c} onClose={() => setOpen(null)} />}
      {open && typeof open === "object" && <RemovePaymentDialog center={c} payment={open.remove} onClose={() => setOpen(null)} />}
    </>
  );
}

function useReactivate(id: string) {
  const qc = useQueryClient();
  return useAction(async () => {
    const c = await call(
      api.PATCH("/api/v1/platform/centers/{center_id}", { params: { path: { center_id: id } }, body: { suspended: false } }),
    );
    qc.invalidateQueries({ queryKey: ["platform"] });
    notify(`${c.name} can sign in again`);
  });
}

function Subscription({ c }: { c: Center }) {
  const received = c.payments.reduce((s, p) => s + p.amount_paise, 0);
  const late = daysSince(c.next_due_on);
  const line =
    c.status === "suspended"
      ? "Nobody at this center can sign in. Their data is kept."
      : c.status === "overdue"
        ? `Payment was due ${date(c.next_due_on)}, ${late} ${late === 1 ? "day" : "days"} ago.`
        : late === 0
          ? `Payment is due today.`
          : `Paid until ${date(previousDay(c.next_due_on))}. Next payment due ${date(c.next_due_on)}.`;
  return (
    <section className="sheet grid grid-cols-2 gap-x-6 gap-y-7 p-7 md:grid-cols-[1.6fr_1fr_1fr_1fr] md:items-end">
      <div className="col-span-2 md:col-span-1">
        <p className="label">Subscription</p>
        <p className="display mt-2 text-[34px] leading-none">
          <SubStatus c={c} detail />
        </p>
        <p className="mt-2.5 text-muted">{line}</p>
      </div>
      <Figure label="Monthly price" value={money(c.price_paise, { short: true })} />
      <Figure label="Last paid" value={c.last_paid_on ? date(c.last_paid_on) : "Never"} />
      <Figure label="Received in total" value={money(received, { short: true })} />
    </section>
  );
}

function previousDay(iso: string): string {
  const d = new Date(`${iso}T00:00:00`);
  d.setDate(d.getDate() - 1);
  return d.toLocaleDateString("en-CA");
}

function Today({ c }: { c: Center }) {
  return (
    <section className="sheet p-7">
      <h2 className="font-semibold">Today</h2>
      <dl className="mt-5 grid grid-cols-2 gap-x-6 gap-y-6 sm:grid-cols-4">
        <Stat label="Students" value={c.students.toLocaleString("en-IN")} />
        <Stat label="Parents owe" value={money(c.outstanding_paise, { short: true })} note="past the due date" />
        <Stat label="Last active" value={c.last_active_at ? date(c.last_active_at) : "Never"} />
        <Stat label="Online payments" value={c.gateway_connected ? "Set up" : "Not set up"} />
        <Stat label="Groups" value={String(c.groups)} />
        <Stat label="Teachers" value={String(c.teachers)} />
        <Stat label="Branches" value={String(c.branches)} />
      </dl>
    </section>
  );
}

function Activity({ c }: { c: Center }) {
  const { period, setPeriod } = usePlatformPeriod();
  const share = c.collected_paise ? Math.round((c.online_paise / c.collected_paise) * 100) : null;
  return (
    <section className="sheet min-w-0 p-2">
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 pt-5">
        <h2 className="font-semibold">Activity</h2>
        <MonthRangePicker value={period} onChange={setPeriod} />
      </div>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-6 px-5 pb-6 pt-5 sm:grid-cols-3 lg:grid-cols-6">
        <Stat
          label="Fees collected"
          value={money(c.collected_paise, { short: true })}
          note={share == null ? undefined : `${share}% paid online`}
        />
        <Stat
          label="Spent"
          value={money(c.expenses_paise, { short: true })}
          note={`${c.expense_count} ${c.expense_count === 1 ? "expense" : "expenses"}`}
        />
        <Stat label="New students" value={c.new_students.toLocaleString("en-IN")} />
        <Stat label="Classes marked" value={c.classes_marked.toLocaleString("en-IN")} />
        <Stat label="WhatsApp messages" value={c.messages.toLocaleString("en-IN")} />
        <Stat label="Paid you" value={money(c.received_paise, { short: true })} />
      </dl>
      {c.months.length > 1 && (
        <div className="overflow-x-auto">
          <table className="ledger">
            <thead>
              <tr>
                <th>Month</th>
                <th className="r">Fees collected</th>
                <th className="r">Paid online</th>
                <th className="r">Spent</th>
                <th className="r">New students</th>
                <th className="r">Classes marked</th>
                <th className="r">Messages</th>
                <th className="r">Paid you</th>
              </tr>
            </thead>
            <tbody>
              {c.months.map((m) => (
                <tr key={m.month}>
                  <td className="whitespace-nowrap font-medium">{monthLabel(m.month.slice(0, 7))}</td>
                  <td className="r">
                    <Money paise={m.collected_paise} className={m.collected_paise ? undefined : "text-faint"} />
                  </td>
                  <td className="r num text-muted">
                    {m.collected_paise ? `${Math.round((m.online_paise / m.collected_paise) * 100)}%` : ""}
                  </td>
                  <td className="r">
                    <Money paise={m.spent_paise} className={m.spent_paise ? undefined : "text-faint"} />
                  </td>
                  <Count n={m.new_students} />
                  <Count n={m.classes_marked} />
                  <Count n={m.messages} />
                  <td className="r">
                    <Money paise={m.received_paise} className={m.received_paise ? undefined : "text-faint"} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** What the center recorded spending in the period: the split, and its latest expenses. */
function Expenses({ c }: { c: Center }) {
  const { within } = usePlatformPeriod();
  const split = (rows: Center["expense_categories"]) =>
    rows.map((r) => ({ key: r.name, label: r.name, paise: r.amount_paise, count: r.count }));
  return (
    <section className="min-w-0">
      <h2 className="mb-3 px-1 font-semibold">
        Expenses{within}
        {c.expense_count > 0 && (
          <span className="font-normal text-muted">
            {" "}
            · {money(c.expenses_paise)} across {c.expense_count} {c.expense_count === 1 ? "expense" : "expenses"}
          </span>
        )}
      </h2>
      {c.expense_count === 0 ? (
        <section className="sheet">
          <Empty title={`No expenses recorded${within}`}>What the center spends shows up here once it adds expenses.</Empty>
        </section>
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="min-w-0 space-y-6">
            <Bars title="By category" rows={split(c.expense_categories)} total={c.expenses_paise} />
            {c.expense_branches.length > 1 && (
              <Bars title="By branch" rows={split(c.expense_branches)} total={c.expenses_paise} />
            )}
          </div>
          <section className="sheet min-w-0 p-2">
            <h3 className="px-4 pb-1 pt-4 font-semibold">Latest expenses</h3>
            <ul className="divide-y divide-rule px-4 pb-2">
              {c.recent_expenses.map((e) => (
                <li key={e.id} className="flex items-start justify-between gap-4 py-2.5">
                  <span className="min-w-0">
                    <span className="block truncate font-medium">{e.title}</span>
                    <span className="block truncate text-[13px] text-muted">
                      {date(e.spent_on, { short: true })} · {e.category}
                      {c.branches > 1 && ` · ${e.branch}`}
                    </span>
                  </span>
                  <Money paise={e.amount_paise} className="font-medium" />
                </li>
              ))}
            </ul>
            {c.expense_count > c.recent_expenses.length && (
              <p className="px-4 pb-3 text-[12px] text-faint">
                The latest {c.recent_expenses.length} of {c.expense_count}.
              </p>
            )}
          </section>
        </div>
      )}
    </section>
  );
}

function Branches({ c }: { c: Center }) {
  return (
    <section className="sheet min-w-0 p-2">
      <h2 className="px-4 pb-1 pt-4 font-semibold">Branches</h2>
      <div className="overflow-x-auto">
        <table className="ledger">
          <thead>
            <tr>
              <th>Branch</th>
              <th className="r">Students</th>
              <th>GSTIN</th>
              <th>Online payments</th>
            </tr>
          </thead>
          <tbody>
            {c.branch_list.map((b) => (
              <tr key={b.id}>
                <td className="font-medium">{b.name}</td>
                <Count n={b.students} />
                <td className="num whitespace-nowrap text-muted">{b.gstin ?? <span className="text-faint">None</span>}</td>
                <td className={b.gateway_connected ? "text-accent" : "text-faint"}>
                  {b.gateway_connected ? "Set up" : "Not set up"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function People({ c }: { c: Center }) {
  return (
    <section className="sheet min-w-0 p-2">
      <h2 className="px-4 pb-1 pt-4 font-semibold">People who sign in</h2>
      <div className="overflow-x-auto">
        <table className="ledger">
          <thead>
            <tr>
              <th>Name</th>
              <th>Role</th>
              <th>Last signed in</th>
            </tr>
          </thead>
          <tbody>
            {c.users.map((u) => (
              <tr key={u.id}>
                <td>
                  <span className={u.active ? "block font-medium" : "block font-medium text-faint"}>{u.name}</span>
                  <span className="block truncate text-[13px] text-muted">{u.email}</span>
                </td>
                <td className="whitespace-nowrap text-muted">
                  {u.role === "owner" ? "Owner" : "Teacher"}
                  {!u.active && " · off"}
                </td>
                <td className="whitespace-nowrap text-muted">{u.last_login_at ? date(u.last_login_at) : "Never"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Payments({ c, onRemove }: { c: Center; onRemove: (p: Center["payments"][number]) => void }) {
  return (
    <section className="sheet min-w-0 p-2">
      <h2 className="px-4 pb-1 pt-4 font-semibold">Payments to you</h2>
      {c.payments.length === 0 ? (
        <Empty title="No payments yet">Record one when this center pays you.</Empty>
      ) : (
        <div className="overflow-x-auto">
          <table className="ledger">
            <thead>
              <tr>
                <th>Paid on</th>
                <th className="r">Amount</th>
                <th>Covers</th>
                <th>Paid by</th>
                <th>Reference</th>
                <th>
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {c.payments.map((p, i) => (
                <tr key={p.id}>
                  <td className="whitespace-nowrap font-medium">{date(p.paid_on)}</td>
                  <td className="r">
                    <Money paise={p.amount_paise} />
                  </td>
                  <td className="whitespace-nowrap text-muted">
                    {date(p.covers_from, { short: true })} to {date(p.covers_to)}
                    <span className="text-faint">
                      {" "}
                      · {p.months} {p.months === 1 ? "month" : "months"}
                    </span>
                  </td>
                  <td className="whitespace-nowrap text-muted">{MODE_LABEL[p.mode] ?? p.mode}</td>
                  <td className="num text-muted">{p.reference ?? ""}</td>
                  <td className="r">
                    {i === 0 && (
                      <button className="btn btn-danger btn-sm" onClick={() => onRemove(p)}>
                        Remove
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function Figure({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="label">{label}</p>
      <p className="mt-2 text-[22px] font-semibold leading-none text-ink">{value}</p>
    </div>
  );
}

function Stat({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div>
      <dt className="label">{label}</dt>
      <dd className="mt-1.5 text-[17px] font-semibold leading-tight text-ink">{value}</dd>
      {note && <dd className="mt-0.5 text-[12px] text-muted">{note}</dd>}
    </div>
  );
}

function Count({ n }: { n: number }) {
  return <td className={`r num ${n ? "" : "text-faint"}`}>{n.toLocaleString("en-IN")}</td>;
}
