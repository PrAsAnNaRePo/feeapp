"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";
import { AttendanceTab } from "@/components/attendance";
import { CollectForm } from "@/components/collect-form";
import { Totals, TrendSection, useDashboard, withinLabel } from "@/components/dashboard-parts";
import { ordinal } from "@/components/day-picker";
import { FeeEditor, feeFromGroup, feeToApi } from "@/components/fee-editor";
import { MonthRangePicker, periodLabel, periodParam } from "@/components/month-range";
import { ReminderFields } from "@/components/reminder-fields";
import { ScheduleFields, type Schedule } from "@/components/schedule-fields";
import { TransactionsView } from "@/components/transactions-view";
import { Dialog, Empty, ErrorNote, Field, Loading, PageHeader, Segmented, Switch, cx, notify, useAction } from "@/components/ui";
import { api, call, download, type Schemas } from "@/lib/api";
import { date, phone, todayIso } from "@/lib/format";
import { WEEKDAYS, feeSummary, weekdaysLabel } from "@/lib/groups";
import { useUrlState } from "@/lib/url-state";

type Group = Schemas["GroupOut"];

export default function GroupPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Group />
    </Suspense>
  );
}

const TABS = [
  { value: "dashboard", label: "Dashboard" },
  { value: "members", label: "Members" },
  { value: "transactions", label: "Transactions" },
  { value: "collect", label: "Instant collect" },
  { value: "attendance", label: "Attendance" },
] as const;
type Tab = (typeof TABS)[number]["value"];

function Group() {
  const { id } = useParams<{ id: string }>();
  const url = useUrlState();
  const group = useQuery({
    queryKey: ["group", id],
    queryFn: () => call(api.GET("/api/v1/groups/{group_id}", { params: { path: { group_id: id } } })),
  });
  const tab: Tab = TABS.find((t) => t.value === url.get("tab"))?.value ?? "dashboard";
  const [editing, setEditing] = useState(false);

  if (group.isPending) return <Loading />;
  if (group.isError) return <Empty title="Group not found">{group.error.message}</Empty>;
  const g = group.data;

  return (
    <>
      <PageHeader
        title={g.name}
        titleAside={<ActiveSwitch group={g} />}
        meta={!g.active && <span className="text-ink">Paused: no new fees, reminders, members or attendance</span>}
      >
        <button className="btn btn-quiet" onClick={() => setEditing(true)}>
          Edit group
        </button>
      </PageHeader>

      <Facts group={g} />

      <div className="mb-5 overflow-x-auto">
        <Segmented label="Group sections" value={tab} onChange={(v) => url.set({ tab: v === "dashboard" ? null : v })} options={[...TABS]} />
      </div>

      {tab === "dashboard" && <DashboardTab group={g} />}
      {tab === "members" && <MembersTab group={g} />}
      {tab === "transactions" && <TransactionsView groupId={g.id} />}
      {tab === "collect" &&
        (g.active ? (
          <CollectForm group={g} />
        ) : (
          <Empty title="This group is paused">Switch it on to collect fees here.</Empty>
        ))}
      {tab === "attendance" && (g.attendance_enabled ? <AttendanceTab group={g} owner /> : <AttendanceOff group={g} />)}

      {editing && <EditGroup group={g} onClose={() => setEditing(false)} />}
    </>
  );
}

/** The group at a glance: members, fee, reminders, class days, when it was made. */
function Facts({ group: g }: { group: Group }) {
  const members = useQuery({
    queryKey: ["group-members", g.id],
    queryFn: () => call(api.GET("/api/v1/groups/{group_id}/members", { params: { path: { group_id: g.id } } })),
  });
  const inactive = members.data?.filter((e) => !e.active).length ?? 0;
  return (
    <dl className="sheet mb-6 grid grid-cols-2 gap-x-8 gap-y-5 p-6 sm:grid-cols-3 lg:grid-cols-5">
      <Fact label="Members">
        {g.member_count} active{inactive > 0 && <span className="text-muted"> · {inactive} inactive</span>}
      </Fact>
      <Fact label="Fee">{feeSummary(g)}</Fact>
      <Fact label="Reminders">
        {g.reminders.length ? `${g.reminders.map(ordinal).join(" and ")} of the month` : <span className="text-muted">None</span>}
      </Fact>
      <Fact label="Class days">
        {g.attendance_enabled ? (
          <span className="flex gap-1.5" aria-label={weekdaysLabel(g.working_days)}>
            {WEEKDAYS.map((d) => (
              <span key={d.n} aria-hidden className={g.working_days.includes(d.n) ? "font-semibold text-accent" : "text-faint"}>
                {d.short[0]}
              </span>
            ))}
          </span>
        ) : (
          <span className="text-muted">No attendance</span>
        )}
      </Fact>
      <Fact label="Created on">{date(g.created_at)}</Fact>
    </dl>
  );
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-[12px] text-muted">{label}</dt>
      <dd className="mt-1 text-ink">{children}</dd>
    </div>
  );
}

// ---- dashboard: this group's collected / billed / yet to collect and trend ------------------

function DashboardTab({ group }: { group: Group }) {
  const { url, period, allTime, single, query, views, by, setBy, dash } = useDashboard({ group_id: group.id });
  const report = () =>
    download("/dues/export", {
      group_id: [group.id],
      due_from: allTime ? undefined : query.range_from,
      due_to: allTime ? undefined : (query.range_to ?? monthEnd(query.range_from)),
    }).catch((e) => notify(e.message));
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <p className="text-muted">{dash.data && (allTime ? `Everything up to ${date(dash.data.range_to)}` : periodLabel(period))}</p>
        <div className="flex flex-wrap items-center gap-2">
          <button className="btn btn-quiet" onClick={report} title="This group's fees due in the period, as a CSV file">
            Download report
          </button>
          <MonthRangePicker value={period} onChange={(p) => url.set({ period: periodParam(p) })} />
        </div>
      </div>
      {dash.isPending ? (
        <Loading />
      ) : dash.isError ? (
        <Empty title="Couldn't load this group's figures">{dash.error.message}</Empty>
      ) : (
        <>
          <Totals d={dash.data} within={withinLabel(dash.data, single)} />
          <div className="mt-6">
            <TrendSection d={dash.data} views={views} by={by} onBy={setBy} />
          </div>
        </>
      )}
    </>
  );
}

/** Last day of the month that `iso` (YYYY-MM-DD) falls in. */
function monthEnd(iso: string): string {
  const [y, m] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m, 0)).toISOString().slice(0, 10);
}

// ---- members ------------------------------------------------------------------------------------

function MembersTab({ group }: { group: Group }) {
  const [adding, setAdding] = useState(false);
  const enrolled = useQuery({
    queryKey: ["group-members", group.id],
    queryFn: () => call(api.GET("/api/v1/groups/{group_id}/members", { params: { path: { group_id: group.id } } })),
  });
  const [q, setQ] = useState("");
  const [show, setShow] = useState<"all" | "active" | "inactive">("all");
  const [unpaid, setUnpaid] = useState(false);
  const [sort, setSort] = useState<"name" | "newest" | "oldest">("name");
  // A group's members all load at once, so filtering and sorting happen right here.
  const rows = useMemo(() => {
    const text = q.trim().toLowerCase();
    const digits = text.replace(/\D/g, "");
    return (enrolled.data ?? [])
      .filter((e) => !text || e.member.name.toLowerCase().includes(text) || (digits.length > 0 && e.member.phone.includes(digits)))
      .filter((e) => show === "all" || e.active === (show === "active"))
      .filter((e) => !unpaid || e.owed_paise > 0)
      .sort((a, b) =>
        sort === "name" ? a.member.name.localeCompare(b.member.name) : sort === "newest" ? b.joined_on.localeCompare(a.joined_on) : a.joined_on.localeCompare(b.joined_on),
      );
  }, [enrolled.data, q, show, unpaid, sort]);
  const filtered = q.trim() !== "" || show !== "all" || unpaid;

  return (
    <section className="sheet p-2">
      <div className="flex items-center justify-between px-4 pb-1 pt-3">
        <p className="text-muted">Joining starts their fees from the joining date.</p>
        {group.active && (
          <button className="btn btn-primary" onClick={() => setAdding(true)}>
            Add members
          </button>
        )}
      </div>
      {!!enrolled.data?.length && (
        <div className="flex flex-wrap items-center gap-2 px-4 pb-3 pt-2">
          <input type="search" className="input w-full sm:w-56" placeholder="Search name or phone" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search members" />
          <Segmented
            label="Show members"
            value={show}
            onChange={setShow}
            options={[
              { value: "all", label: "All" },
              { value: "active", label: "Active" },
              { value: "inactive", label: "Inactive" },
            ]}
          />
          <label className="flex items-center gap-2 px-1 text-[13px]">
            <input type="checkbox" className="h-4 w-4 accent-check" checked={unpaid} onChange={(e) => setUnpaid(e.target.checked)} />
            Has unpaid fees
          </label>
          <select className="input w-auto sm:ml-auto" value={sort} onChange={(e) => setSort(e.target.value as typeof sort)} aria-label="Sort members">
            <option value="name">Name, A to Z</option>
            <option value="newest">Newest joined first</option>
            <option value="oldest">Oldest joined first</option>
          </select>
        </div>
      )}
      {enrolled.isPending ? (
        <Loading />
      ) : !enrolled.data?.length ? (
        <Empty title="No one in this group yet" />
      ) : !rows.length ? (
        <Empty title="No members match">
          {filtered && (
            <button
              className="font-medium text-accent hover:text-accent-deep"
              onClick={() => {
                setQ("");
                setShow("all");
                setUnpaid(false);
              }}
            >
              Clear filters
            </button>
          )}
        </Empty>
      ) : (
        <table className="ledger">
          <thead>
            <tr>
              <th>Name</th>
              <th className="hidden sm:table-cell">Mobile</th>
              <th>Joined</th>
              <th className="r">Status</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((e) => (
              <tr key={e.id} className={e.active ? undefined : "text-muted"}>
                <td>
                  <span className={cx("block font-medium", !e.active && "text-muted")}>{e.member.name}</span>
                  {!e.active && e.left_on && <span className="block text-[12px]">Inactive since {date(e.left_on)}</span>}
                </td>
                <td className="num hidden sm:table-cell">{phone(e.member.phone)}</td>
                <td className="whitespace-nowrap">{date(e.joined_on)}</td>
                <td className="r">
                  <MemberSwitch groupId={group.id} enrollment={e} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {adding && <AddMembers group={group} onClose={() => setAdding(false)} enrolledIds={enrolled.data?.map((e) => e.member.id) ?? []} />}
    </section>
  );
}

function AddMembers({ group, onClose, enrolledIds }: { group: Group; onClose: () => void; enrolledIds: string[] }) {
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [joinedOn, setJoinedOn] = useState(todayIso());
  const members = useQuery({
    queryKey: ["members", "pick", group.branch_id, q],
    queryFn: () => call(api.GET("/api/v1/members", { params: { query: { branch_id: group.branch_id, q: q || undefined, page_size: 100 } } })),
  });
  const candidates = (members.data?.items ?? []).filter((m) => !enrolledIds.includes(m.id));
  const save = useAction(async () => {
    const r = await call(
      api.POST("/api/v1/groups/{group_id}/members", { params: { path: { group_id: group.id } }, body: { member_ids: picked, joined_on: joinedOn } }),
    );
    ["group-members", "group", "members", "dues", "dashboard"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
    notify(`${r.enrolled.length} added`);
    onClose();
  });

  return (
    <Dialog open onClose={onClose} title={`Add to ${group.name}`}>
      <div className="space-y-4">
        <input type="search" className="input" placeholder="Search members" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search members" />
        <ul className="-mx-2 max-h-72 overflow-auto">
          {candidates.map((m) => (
            <li key={m.id}>
              <label className="flex cursor-pointer items-center gap-3 rounded-md px-2 py-2 hover:bg-band">
                <input
                  type="checkbox"
                  className="h-4 w-4 accent-check"
                  checked={picked.includes(m.id)}
                  onChange={(e) => setPicked(e.target.checked ? [...picked, m.id] : picked.filter((x) => x !== m.id))}
                />
                <span className="flex-1">{m.name}</span>
                <span className="num text-[13px] text-muted">{phone(m.phone)}</span>
              </label>
            </li>
          ))}
          {!members.isPending && candidates.length === 0 && (
            <li className="px-2 py-6 text-center text-muted">
              No one to add. <Link href="/members" className="font-medium text-accent">Add members</Link> first.
            </li>
          )}
        </ul>
        <Field label="Joined on" hint="Fees are billed from this date, including past months.">
          <input type="date" className="input sm:max-w-[200px]" value={joinedOn} onChange={(e) => setJoinedOn(e.target.value)} />
        </Field>
        <ErrorNote error={save.error} />
        <button className="btn btn-primary" disabled={!picked.length || save.busy} onClick={() => save.run()}>
          {save.busy ? "Adding…" : picked.length ? `Add ${picked.length}` : "Add"}
        </button>
      </div>
    </Dialog>
  );
}

// ---- attendance ---------------------------------------------------------------------------------

function AttendanceOff({ group }: { group: Group }) {
  const qc = useQueryClient();
  const turnOn = useAction(async () => {
    await call(
      api.PATCH("/api/v1/groups/{group_id}", {
        params: { path: { group_id: group.id } },
        body: { attendance_enabled: true, working_days: group.working_days.length ? group.working_days : [1, 2, 3, 4, 5] },
      }),
    );
    qc.invalidateQueries({ queryKey: ["group", group.id] });
    notify("Attendance turned on. Change class days in Edit group.");
  });
  return (
    <section className="sheet">
      <Empty title="Attendance is off for this group">
        <p>Turn it on to mark who came to each class. Fees don&apos;t change.</p>
        <button className="btn btn-primary mt-4" disabled={turnOn.busy} onClick={() => turnOn.run()}>
          Turn on attendance
        </button>
        <ErrorNote error={turnOn.error} />
      </Empty>
    </section>
  );
}

// ---- edit ---------------------------------------------------------------------------------------

function EditGroup({ group, onClose }: { group: Group; onClose: () => void }) {
  const qc = useQueryClient();
  const [name, setName] = useState(group.name);
  const [schedule, setSchedule] = useState<Schedule>(toSchedule(group));
  const [fee, setFee] = useState(feeFromGroup(group));
  const [reminders, setReminders] = useState<number[]>(group.reminders);

  const refresh = () => ["group", "groups", "dashboard"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
  const save = useAction(async () => {
    const attendance = group.billing_type === "attendance" || schedule.attendance_enabled;
    await call(
      api.PATCH("/api/v1/groups/{group_id}", {
        params: { path: { group_id: group.id } },
        body: {
          name,
          attendance_enabled: attendance,
          working_days: attendance ? schedule.working_days : group.working_days,
          join_policy: schedule.join_policy,
          reminders,
        },
      }),
    );
    if (JSON.stringify(fee) !== JSON.stringify(feeFromGroup(group))) {
      await call(api.PUT("/api/v1/groups/{group_id}/fee", { params: { path: { group_id: group.id } }, body: feeToApi(fee) }));
    }
    refresh();
    notify("Group saved");
    onClose();
  });

  return (
    <Dialog open onClose={onClose} title="Edit group">
      <form
        className="space-y-7"
        onSubmit={(e) => {
          e.preventDefault();
          save.run();
        }}
      >
        <Field label="Group name">
          <input className="input" required value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <div>
          <FeeEditor value={fee} onChange={setFee} lockType />
          <p className="mt-2 text-[13px] text-muted">Fee changes apply to fees billed from now on.</p>
        </div>
        <ReminderFields value={reminders} onChange={setReminders} dueDay={fee.type === "fixed" && fee.recurrence !== "one_time" ? Number(fee.dueDay) : undefined} />
        <ScheduleFields
          value={schedule}
          onChange={setSchedule}
          forceAttendance={group.billing_type === "attendance"}
          recurring={group.billing_type === "fixed" && fee.recurrence !== "one_time"}
        />
        <ErrorNote error={save.error} />
        <button className="btn btn-primary" disabled={save.busy}>
          {save.busy ? "Saving…" : "Save"}
        </button>
      </form>
    </Dialog>
  );
}

function toSchedule(g: Group): Schedule {
  return {
    attendance_enabled: g.attendance_enabled,
    working_days: g.working_days.length ? g.working_days : [1, 2, 3, 4, 5],
    join_policy: g.join_policy,
  };
}

/** Switch the group on or off. Off pauses it: no new fees, reminders, members or attendance. */
function ActiveSwitch({ group }: { group: Group }) {
  const qc = useQueryClient();
  const toggle = useToggle(async (active: boolean) => {
    await call(api.PATCH("/api/v1/groups/{group_id}", { params: { path: { group_id: group.id } }, body: { active } }));
    await Promise.all(["group", "groups", "dashboard"].map((k) => qc.invalidateQueries({ queryKey: [k] })));
    notify(active ? "Group is active again" : "Group paused");
  });
  return <Switch checked={group.active} onChange={toggle.run} busy={toggle.busy} label="Group active" />;
}

/** Freeze a member in this group (no new fees, automatic messages or attendance) or switch them back on. */
function MemberSwitch({ groupId, enrollment: e }: { groupId: string; enrollment: Schemas["GroupMemberOut"] }) {
  const qc = useQueryClient();
  const toggle = useToggle(async (active: boolean) => {
    await call(api.PATCH("/api/v1/groups/{group_id}/members/{member_id}", { params: { path: { group_id: groupId, member_id: e.member.id } }, body: { active } }));
    await Promise.all(["group-members", "group", "members", "attendance", "dues"].map((k) => qc.invalidateQueries({ queryKey: [k] })));
    notify(active ? `${e.member.name} is active again` : `${e.member.name} is inactive in this group`);
  });
  return <Switch checked={e.active} onChange={toggle.run} busy={toggle.busy} label={`${e.member.name} active in this group`} />;
}

/** Run an on/off change, reporting failures as a toast (a switch has no room for an error line). */
function useToggle(fn: (next: boolean) => Promise<void>) {
  const [busy, setBusy] = useState(false);
  const run = async (next: boolean) => {
    setBusy(true);
    try {
      await fn(next);
    } catch (e) {
      notify(e instanceof Error ? e.message : "Couldn't save that change");
    } finally {
      setBusy(false);
    }
  };
  return { run, busy };
}
