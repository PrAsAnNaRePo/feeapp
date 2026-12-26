"use client";

import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { DueDrawer } from "@/components/due-drawer";
import { MonthRangePicker, parsePeriod, periodLabel, periodParam, type Period } from "@/components/month-range";
import { Pager } from "@/components/pager";
import { Dialog, DueStatus, Empty, Loading, Money, PageHeader, Segmented, notify, usePopover } from "@/components/ui";
import { api, call, download, type Schemas } from "@/lib/api";
import { date, phone } from "@/lib/format";
import { useBranchParam } from "@/lib/session";
import { useUrlState } from "@/lib/url-state";

const TABS = [
  { value: "", label: "Recent" },
  { value: "overdue", label: "Overdue" },
  { value: "pending", label: "Pending" },
  { value: "partial", label: "Part paid" },
  { value: "paid", label: "Paid" },
] as const;
type Tab = (typeof TABS)[number]["value"];

const PAGE_SIZE = 50;

const METHODS = [
  { value: "online", label: "Via payment link" },
  { value: "cash", label: "Cash" },
  { value: "upi_direct", label: "UPI" },
  { value: "bank_transfer", label: "Bank transfer" },
  { value: "cheque", label: "Cheque" },
] as const;

const SORTS = ["due", "-due", "paid", "-paid", "amount", "-amount", "balance", "-balance"] as const;
type Sort = (typeof SORTS)[number];
type SortKey = "due" | "paid" | "amount" | "balance";
const FIRST_DIR: Record<SortKey, Sort> = { due: "due", paid: "-paid", amount: "-amount", balance: "-balance" }; // first click: oldest due, latest paid, biggest money

/** The list entry whose value is `v`, so URL params are only ever known values. */
const pick = <T extends { value: string; label: string }>(list: readonly T[], v: string | null) => list.find((o) => o.value === v);

/** First and last day of a month range, as ISO dates. */
function monthBounds(p: Exclude<Period, "all">) {
  const iso = (m: number, day: number) => new Date(Date.UTC(Math.floor(m / 12), m % 12, day)).toISOString().slice(0, 10);
  return { from: iso(p.from, 1), to: iso(p.to + 1, 0) };
}

/**
 * The Transactions list. On the Transactions page it covers the branch; on a group's page
 * (`groupId`) it is locked to that group and adds a Send reminders list.
 */
export function TransactionsView({ groupId }: { groupId?: string }) {
  const url = useUrlState();
  const branchParam = useBranchParam();
  const branch = groupId ? {} : branchParam; // a group belongs to one branch already
  const status = (url.get("status") ?? "") as Tab;
  const page = Number(url.get("page") ?? 1);
  const memberId = url.get("member") ?? undefined;
  // Comma-separated ids; a single id (links from a group or event page) reads the same way.
  const groupIds = groupId ? [groupId] : (url.get("group") ?? "").split(",").filter(Boolean);
  const eventIds = groupId ? [] : (url.get("event") ?? "").split(",").filter(Boolean);
  const [q, setQ] = useState(url.get("q") ?? "");
  const method = pick(METHODS, url.get("method"));
  // No `when` means any date; parsePeriod reads anything else (an unknown value is this month).
  const when: Period = url.get("when") == null ? "all" : parsePeriod(url.get("when"));
  const sort = SORTS.find((v) => v === url.get("sort"));
  const [showFilters, setShowFilters] = useState(false);

  // Search as you type, without a request per keystroke.
  useEffect(() => {
    const t = setTimeout(() => url.get("q") !== (q || null) && url.set({ q: q || null, page: null }), 300);
    return () => clearTimeout(t);
  }, [q, url]);

  const range = when === "all" ? null : monthBounds(when);
  const filters = {
    ...branch,
    status: status || undefined,
    q: url.get("q") || undefined,
    member_id: memberId,
    group_id: groupIds.length ? groupIds : undefined,
    event_id: eventIds.length ? eventIds : undefined,
    mode: method?.value,
    due_from: range?.from,
    due_to: range?.to,
    sort,
  } as const;
  const query = { ...filters, page, page_size: PAGE_SIZE };
  const dues = useQuery({
    queryKey: ["dues", query],
    queryFn: () => call(api.GET("/api/v1/dues", { params: { query } })),
    placeholderData: keepPreviousData,
  });

  const groups = useQuery({
    queryKey: ["groups", branch],
    queryFn: () => call(api.GET("/api/v1/groups", { params: { query: branch } })),
    enabled: !groupId && (showFilters || groupIds.length > 0),
  });
  const events = useQuery({
    queryKey: ["events", branch],
    queryFn: () => call(api.GET("/api/v1/events", { params: { query: branch } })),
    enabled: !groupId && (showFilters || eventIds.length > 0),
  });

  const filter = (changes: Record<string, string | null>) => url.set({ ...changes, page: null });
  const active = [
    method?.label,
    !groupId && picked(groupIds, eventIds, groups.data, events.data),
    memberId && "One member",
    when !== "all" && `Due ${when.from === when.to ? "in " : ""}${periodLabel(when)}`,
  ].filter(Boolean) as string[];
  const clear = () => filter({ method: null, group: null, event: null, member: null, when: null });
  // exports exactly what the list shows: same tab, filters, search and sort
  const exportCsv = (
    <button className="btn btn-quiet" onClick={() => download("/dues/export", filters).catch((e) => notify(e.message))}>
      Export CSV
    </button>
  );
  const [reminding, setReminding] = useState(false);

  return (
    <>
      {!groupId && (
        <PageHeader title="Transactions" meta="Every fee requested, and what's been paid against it.">
          {exportCsv}
        </PageHeader>
      )}

      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <Segmented label="Filter by status" value={status} onChange={(v) => filter({ status: v || null })} options={[...TABS]} />
        <div className="flex w-full gap-2 sm:w-auto">
          <button
            type="button"
            className={`btn shrink-0 ${showFilters ? "bg-band text-ink" : "btn-quiet"}`}
            aria-expanded={showFilters}
            aria-controls="transaction-filters"
            onClick={() => setShowFilters(!showFilters)}
          >
            Filters{active.length > 0 && <span className="num ml-1.5 text-muted">{active.length}</span>}
          </button>
          <input
            type="search"
            className="input min-w-0 flex-1 sm:w-72"
            placeholder="Search name, phone or fee"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            aria-label="Search transactions"
          />
          {groupId && exportCsv}
          {groupId && (
            <button className="btn btn-primary shrink-0" onClick={() => setReminding(true)}>
              Send reminders
            </button>
          )}
        </div>
      </div>

      {showFilters && (
        <div id="transaction-filters" className="mb-4 flex flex-wrap items-center gap-2">
          <select className="input w-full sm:w-auto" aria-label="Payment method" value={method?.value ?? ""} onChange={(e) => filter({ method: e.target.value || null })}>
            <option value="">Any payment method</option>
            {METHODS.map((m) => (
              <option key={m.value} value={m.value}>{m.label}</option>
            ))}
          </select>
          {!groupId && (
            <GroupsAndEvents
              groups={groups.data ?? []}
              events={events.data ?? []}
              groupIds={groupIds}
              eventIds={eventIds}
              onChange={(g, e) => filter({ group: g.join(",") || null, event: e.join(",") || null })}
            />
          )}
          <div className="w-full sm:w-auto">
            <MonthRangePicker value={when} onChange={(p: Period) => filter({ when: p === "all" ? null : (periodParam(p) ?? "this") })} />
          </div>
        </div>
      )}

      {active.length > 0 && (
        <div className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-2 text-[13px]">
          <span className="text-muted">
            Showing <span className="font-medium text-ink">{active.join(" · ")}</span>
          </span>
          <button type="button" className="btn btn-sm gap-1.5 bg-band text-ink hover:bg-rule" onClick={clear}>
            <svg width="8" height="8" viewBox="0 0 8 8" aria-hidden>
              <path d="M1 1l6 6M7 1L1 7" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
            </svg>
            Clear filters
          </button>
        </div>
      )}

      <section className="sheet p-2">
        {dues.isPending ? (
          <Loading />
        ) : dues.isError ? (
          <Empty title="Couldn't load transactions">{dues.error.message}</Empty>
        ) : dues.data.items.length === 0 ? (
          <Empty title={url.get("q") || active.length || status ? "No matches" : "Nothing here yet"}>
            {url.get("q")
              ? "Try a different name or number."
              : active.length
                ? "Try removing a filter."
                : status
                  ? "Nothing with this status right now."
                  : groupId
                    ? "Fees appear here once members are added to this group."
                    : "Fees appear here once members are added to groups, or when you use Instant collect."}
          </Empty>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="ledger">
                <thead>
                  <tr>
                    <th>Payer</th>
                    <th>For</th>
                    <SortHead col="due" sort={sort} onSort={(v) => filter({ sort: v })}>Due</SortHead>
                    <SortHead col="paid" sort={sort} onSort={(v) => filter({ sort: v })}>Paid on</SortHead>
                    <SortHead col="amount" sort={sort} onSort={(v) => filter({ sort: v })} right>Amount</SortHead>
                    <SortHead col="balance" sort={sort} onSort={(v) => filter({ sort: v })} right>Balance</SortHead>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {dues.data.items.map((d) => (
                    <tr
                      key={d.id}
                      data-href
                      tabIndex={0}
                      onClick={() => url.set({ due: d.id })}
                      onKeyDown={(e) => e.key === "Enter" && url.set({ due: d.id })}
                    >
                      <td>
                        <span className="block whitespace-nowrap font-medium">{d.payer.name}</span>
                        <span className="block text-[13px] text-muted">{phone(d.payer.phone)}</span>
                      </td>
                      <td className="max-w-[260px] truncate">{d.title}</td>
                      <td className="whitespace-nowrap">{date(d.due_date, { short: true })}</td>
                      <td className="whitespace-nowrap">{d.last_paid_on && date(d.last_paid_on, { short: true })}</td>
                      <td className="r"><Money paise={d.amount_paise} /></td>
                      <td className="r">
                        {d.outstanding_paise ? <Money paise={d.outstanding_paise} className="font-medium" /> : <span className="text-faint">₹0</span>}
                      </td>
                      <td className="whitespace-nowrap"><DueStatus status={d.status} overdue={d.is_overdue} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pager page={page} pageSize={PAGE_SIZE} total={dues.data.total} onPage={(p) => url.set({ page: String(p) })} />
          </>
        )}
      </section>

      <DueDrawer dueId={url.get("due")} onClose={() => url.set({ due: null })} />
      {groupId && reminding && <SendReminders scope={{ group_id: [groupId] }} onClose={() => setReminding(false)} />}
    </>
  );
}

/** "Class 11", "Class 11, Class 12", or "3 groups, 1 event" once names would get long. */
function picked(
  groupIds: string[],
  eventIds: string[],
  groups: Schemas["GroupOut"][] | undefined,
  events: Schemas["EventOut"][] | undefined,
): string | null {
  const n = groupIds.length + eventIds.length;
  if (n === 0) return null;
  const names = [
    ...groupIds.map((id) => groups?.find((g) => g.id === id)?.name),
    ...eventIds.map((id) => events?.find((e) => e.id === id)?.title),
  ];
  if (n <= 2 && names.every(Boolean)) return names.join(", ");
  const count = (k: number, one: string) => k && `${k} ${one}${k === 1 ? "" : "s"}`;
  return [count(groupIds.length, "group"), count(eventIds.length, "event")].filter(Boolean).join(", ");
}

/** Tick any mix of groups and events; each tick applies straight away. */
function GroupsAndEvents({
  groups,
  events,
  groupIds,
  eventIds,
  onChange,
}: {
  groups: Schemas["GroupOut"][];
  events: Schemas["EventOut"][];
  groupIds: string[];
  eventIds: string[];
  onChange: (groupIds: string[], eventIds: string[]) => void;
}) {
  const { open, setOpen, wrap, trigger } = usePopover();
  const toggle = (list: string[], id: string) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);
  const none = groupIds.length + eventIds.length === 0;
  const section = (title: string, items: { id: string; name: string }[], ids: string[], kind: "group" | "event") =>
    items.length > 0 && (
      <fieldset className="px-1 pb-2">
        <legend className="px-2 pb-1 pt-2 text-[12px] font-medium text-muted">{title}</legend>
        {items.map((it) => (
          <label key={it.id} className="flex cursor-pointer items-center gap-2.5 rounded-md px-2 py-1.5 text-[13px] hover:bg-band">
            <input
              type="checkbox"
              className="h-4 w-4 shrink-0 accent-check"
              checked={ids.includes(it.id)}
              onChange={() =>
                kind === "group" ? onChange(toggle(groupIds, it.id), eventIds) : onChange(groupIds, toggle(eventIds, it.id))
              }
            />
            <span className="min-w-0 truncate">{it.name}</span>
          </label>
        ))}
      </fieldset>
    );

  return (
    <div ref={wrap} className="relative w-full sm:w-auto">
      <button
        ref={trigger}
        type="button"
        className="input inline-flex w-full items-center justify-between gap-2.5 sm:w-auto sm:max-w-[260px]"
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <span className="truncate">{picked(groupIds, eventIds, groups, events) ?? "All groups and events"}</span>
        <svg width="10" height="6" viewBox="0 0 10 6" aria-hidden className={`shrink-0 text-muted transition-transform ${open ? "rotate-180" : ""}`}>
          <path d="M1 1l4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>
      {open && (
        <div
          role="dialog"
          aria-label="Groups and events"
          className="sheet absolute left-0 top-full z-30 mt-2 w-full sm:w-[300px] border border-rule shadow-[0_3px_8px_-3px_rgba(22,33,27,0.22)]"
        >
          <div className="max-h-[340px] overflow-y-auto py-1">
            {section("Groups", groups.map((g) => ({ id: g.id, name: g.name })), groupIds, "group")}
            {section("Events", events.map((e) => ({ id: e.id, name: e.title })), eventIds, "event")}
            {groups.length + events.length === 0 && <p className="px-3 py-3 text-[13px] text-muted">No groups or events yet.</p>}
          </div>
          <div className="flex justify-end border-t border-rule p-2">
            <button type="button" className="btn btn-quiet btn-sm" disabled={none} onClick={() => onChange([], [])}>
              Clear
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

/** Click to sort; click again to flip. The arrow shows the direction only on the sorted column. */
function SortHead({
  col,
  sort,
  onSort,
  right,
  children,
}: {
  col: SortKey;
  sort: Sort | undefined;
  onSort: (v: Sort) => void;
  right?: boolean;
  children: React.ReactNode;
}) {
  const on = sort?.replace("-", "") === col;
  const desc = on && sort!.startsWith("-");
  const next: Sort = on ? (desc ? col : `-${col}`) : FIRST_DIR[col];
  const arrow = (
    <svg width="8" height="10" viewBox="0 0 8 10" aria-hidden className={on ? "" : "opacity-0 group-hover:opacity-40"}>
      <path
        d={desc || !on ? "M1 3.5l3 3 3-3" : "M1 6.5l3-3 3 3"}
        fill="none"
        stroke="currentColor"
        strokeWidth="1.4"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
  return (
    <th className={right ? "r" : undefined} aria-sort={on ? (desc ? "descending" : "ascending") : "none"}>
      <button
        type="button"
        onClick={() => onSort(next)}
        className={`group inline-flex items-center gap-1 hover:text-ink ${on ? "text-ink" : ""}`}
      >
        {/* arrow on the outer side, so right-aligned labels still line up with their numbers */}
        {right && arrow}
        {children}
        {!right && arrow}
      </button>
    </th>
  );
}

const REMIND_LIST_MAX = 200; // shortcut: one page of unpaid fees; page it if a group ever owes more

/** Every unpaid fee in a group or event, none ticked; send a payment-link reminder to the ticked ones. */
export function SendReminders({ scope, onClose }: { scope: { group_id?: string[]; event_id?: string[] }; onClose: () => void }) {
  const qc = useQueryClient();
  const unpaid = useQuery({
    queryKey: ["dues", "to-remind", scope],
    queryFn: () => call(api.GET("/api/v1/dues", { params: { query: { ...scope, status: "unpaid", sort: "due", page_size: REMIND_LIST_MAX } } })),
  });
  const [ticked, setTicked] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const items = unpaid.data?.items ?? [];
  const allTicked = items.length > 0 && ticked.size === items.length;
  const toggle = (id: string) => {
    const next = new Set(ticked);
    if (!next.delete(id)) next.add(id);
    setTicked(next);
  };
  const send = async () => {
    setBusy(true);
    try {
      const r = await call(api.POST("/api/v1/dues/remind", { params: { query: scope }, body: { due_ids: [...ticked] } }));
      notify(
        `${r.sent} ${r.sent === 1 ? "reminder" : "reminders"} sent` +
          (r.skipped ? `, ${r.skipped} skipped (reminded in the last few hours, inactive, or not accepting messages)` : "") +
          (r.failed ? `, ${r.failed} failed` : ""),
      );
      qc.invalidateQueries({ queryKey: ["dues"] });
      onClose();
    } catch (e) {
      notify(e instanceof Error ? e.message : "Couldn't send reminders");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open onClose={onClose} title="Send reminders">
      {unpaid.isPending ? (
        <Loading />
      ) : !items.length ? (
        <Empty title="Nobody owes anything">Every fee here is paid.</Empty>
      ) : (
        <>
          <div className="mb-2 flex flex-wrap items-center justify-between gap-3 text-[13px] text-muted">
            <span>
              Tick who should get a reminder with the payment link.{" "}
              <span className="num font-medium text-ink">{ticked.size}</span> of <span className="num">{items.length}</span> selected
            </span>
            <button
              type="button"
              className="font-medium text-accent hover:text-accent-deep"
              onClick={() => setTicked(allTicked ? new Set() : new Set(items.map((d) => d.id)))}
            >
              {allTicked ? "Unselect all" : "Select all"}
            </button>
          </div>
          <ul className="-mx-2 max-h-[55vh] overflow-auto">
            {items.map((d) => (
              <li key={d.id}>
                <label className="flex cursor-pointer items-center gap-3 rounded-md px-2 py-2.5 hover:bg-paper">
                  <input type="checkbox" className="h-4 w-4 shrink-0 accent-check" checked={ticked.has(d.id)} onChange={() => toggle(d.id)} />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium">{d.payer.name}</span>
                    <span className="block truncate text-[13px] text-muted">
                      {d.title} · due {date(d.due_date, { short: true })}
                    </span>
                  </span>
                  <span className="shrink-0 text-right">
                    <Money paise={d.outstanding_paise} className="block font-medium" />
                    <span className="block text-[13px]">
                      <DueStatus status={d.status} overdue={d.is_overdue} />
                    </span>
                  </span>
                </label>
              </li>
            ))}
          </ul>
          {unpaid.data!.total > items.length && (
            <p className="mt-2 text-[12px] text-muted">Showing the {items.length} oldest unpaid fees.</p>
          )}
          <div className="mt-5 flex items-center gap-2">
            <button className="btn btn-primary" disabled={!ticked.size || busy} onClick={send}>
              {busy ? "Sending…" : ticked.size ? `Send ${ticked.size} ${ticked.size === 1 ? "reminder" : "reminders"}` : "Send reminders"}
            </button>
            <button className="btn btn-quiet" onClick={onClose}>
              Cancel
            </button>
          </div>
        </>
      )}
    </Dialog>
  );
}
