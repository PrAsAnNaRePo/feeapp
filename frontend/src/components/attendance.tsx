"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Dialog, Empty, ErrorNote, Field, Loading, Money, Segmented, cx, notify, useAction } from "@/components/ui";
import { api, call } from "@/lib/api";
import { date, monthIso, monthLabel, shiftMonth, todayIso } from "@/lib/format";
import { weekdaysLabel } from "@/lib/groups";

/** What the grid needs to know about a group (owners pass the full group, teachers a slim one). */
type AttendanceGroup = { id: string; working_days: number[]; active: boolean; billing_type?: string };

type Mark = "present" | "absent";
const SHORT: Record<Mark, string> = { present: "P", absent: "A" };

/**
 * The month grid and the mark-a-day dialog. `owner` adds the month's bill and the
 * Bill button for attendance-billed groups; teachers never see amounts.
 */
export function AttendanceTab({ group, owner = false }: { group: AttendanceGroup; owner?: boolean }) {
  const qc = useQueryClient();
  const [month, setMonth] = useState(monthIso());
  const [day, setDay] = useState<string | null>(null);
  const sheet = useQuery({
    queryKey: ["attendance", group.id, month],
    queryFn: () => call(api.GET("/api/v1/groups/{group_id}/attendance", { params: { path: { group_id: group.id }, query: { month } } })),
  });
  const summary = useQuery({
    queryKey: ["attendance-summary", group.id, month],
    queryFn: () => call(api.GET("/api/v1/groups/{group_id}/attendance/summary", { params: { path: { group_id: group.id }, query: { month } } })),
    enabled: owner,
  });
  const close = useAction(async () => {
    const r = await call(api.POST("/api/v1/groups/{group_id}/attendance/close", { params: { path: { group_id: group.id }, query: { month } } }));
    ["attendance-summary", "dues", "dashboard", "members"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
    notify(r.created ? `${r.created} fees billed` : "Everyone is already billed");
  });

  const columns = useMemo(() => {
    if (!sheet.data) return [];
    const held = sheet.data.sessions.map((s) => s.date);
    return [...new Set([...sheet.data.scheduled_dates, ...held])].sort();
  }, [sheet.data]);
  const byDate = new Map(sheet.data?.sessions.map((s) => [s.date, s]));
  const today = todayIso();
  const monthOver = monthRange(month).to < today;
  // No marking in the future, and none at all while the group is switched off ("" sorts before every date).
  const lastDay = group.active ? today : "";

  // Open a day; switching months loads that month's marks first.
  const openDay = (d: string) => {
    setMonth(d.slice(0, 7));
    setDay(d);
  };
  // "Mark attendance" opens the latest class day so far in the month being viewed (today on a class day).
  const scheduled = sheet.data?.scheduled_dates ?? [];
  const defaultDay = [...scheduled].reverse().find((c) => c <= lastDay) ?? lastDay;

  return (
    <section className="sheet p-2">
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 pb-2 pt-3">
        <p className="text-muted">Class days: {weekdaysLabel(group.working_days)}</p>
        <div className="flex flex-wrap items-center gap-3">
          <MonthPicker month={month} onChange={setMonth} />
          <button className="btn btn-primary" disabled={!group.active} onClick={() => openDay(defaultDay)}>
            Mark attendance
          </button>
        </div>
      </div>
      {sheet.isPending ? (
        <Loading />
      ) : !sheet.data?.members.length ? (
        <Empty title="No members this month">{owner && "Add members in the Members tab, then mark attendance here."}</Empty>
      ) : (
        <div className="overflow-x-auto px-2 pb-2">
          <table className="ledger">
            <thead>
              <tr>
                <th className="sticky left-0 z-10 bg-sheet">Member</th>
                {columns.map((c) => {
                  const s = byDate.get(c);
                  return (
                    <th key={c} className="px-0 text-center">
                      <button
                        className={cx("w-10 rounded-md py-1 leading-tight", c > lastDay ? "cursor-default text-faint" : "hover:bg-band hover:text-ink")}
                        disabled={c > lastDay}
                        onClick={() => openDay(c)}
                        aria-label={`Mark ${date(c)}`}
                      >
                        <span className={cx("block", s?.status === "cancelled" && "line-through")}>{Number(c.slice(8))}</span>
                        <span className="block text-[10px] font-normal">
                          {new Date(`${c}T00:00:00`).toLocaleDateString("en-IN", { weekday: "short" })}
                        </span>
                      </button>
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {sheet.data.members.map((m) => (
                <tr key={m.id}>
                  <td className={cx("sticky left-0 z-10 whitespace-nowrap font-medium", !m.active && "text-faint")}>
                    {m.name}
                    {!m.active && <span className="ml-1.5 text-[12px] font-normal">inactive</span>}
                  </td>
                  {columns.map((c) => {
                    const mark = byDate.get(c)?.marks[m.id] as Mark | undefined;
                    // Greyed and locked on days they weren't in the group (frozen, or before joining).
                    const open = c <= lastDay && enrolledOn(m, c);
                    return (
                      <td key={c} className="p-0.5 text-center text-[13px]">
                        <button
                          disabled={!open}
                          onClick={() => openDay(c)}
                          aria-label={`${m.name}, ${date(c)}: ${!enrolledOn(m, c) ? "not in the group" : (mark ?? "not marked")}`}
                          className={cx(
                            "h-8 w-10 rounded-md",
                            open && "hover:bg-band",
                            !enrolledOn(m, c)
                              ? "text-faint/50"
                              : mark === "present"
                                ? "font-semibold text-accent"
                                : mark === "absent"
                                  ? "text-warn"
                                  : mark
                                    ? "text-muted"
                                    : "text-faint",
                          )}
                        >
                          {mark ? SHORT[mark] : enrolledOn(m, c) ? "·" : "–"}
                        </button>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
          <p className="px-3 pt-3 text-[12px] text-muted">
            <span className="font-semibold text-accent">P</span> present, <span className="text-warn">A</span> absent, and a dot
            means not marked yet. Click any day to mark or change it.
          </p>
        </div>
      )}

      {owner && summary.data && summary.data.classes_held > 0 && (
        <div className="mx-2 mb-2 mt-3 flex flex-wrap items-center justify-between gap-3 rounded-xl bg-paper px-4 py-3">
          <p>
            <span className="font-medium">
              {summary.data.classes_held} {summary.data.classes_held === 1 ? "class" : "classes"} held
            </span>
            {group.billing_type === "attendance" && (
              <span className="text-muted">
                {" "}· bill for {monthLabel(month)}:{" "}
                <Money paise={summary.data.members.reduce((a, m) => a + (m.billed_due_id ? 0 : m.amount_paise), 0)} className="font-medium text-ink" /> not yet billed
              </span>
            )}
          </p>
          {group.billing_type === "attendance" &&
            (summary.data.closed ? (
              <span className="text-muted">Billed</span>
            ) : (
              <button className="btn btn-primary btn-sm" disabled={!monthOver || close.busy || !group.active} onClick={() => close.run()} title={monthOver ? undefined : "You can bill once the month is over"}>
                {monthOver ? "Bill this month" : "Bill after month ends"}
              </button>
            ))}
        </div>
      )}
      <ErrorNote error={close.error} />
      {day && sheet.data?.month === day.slice(0, 7) && (
        <MarkDay
          key={day}
          group={group}
          day={day}
          maxDay={lastDay}
          onDayChange={openDay}
          members={sheet.data.members.filter((m) => enrolledOn(m, day))}
          existing={byDate.get(day)}
          onClose={() => setDay(null)}
          onSaved={() => {
            qc.invalidateQueries({ queryKey: ["attendance", group.id] });
            qc.invalidateQueries({ queryKey: ["attendance-summary", group.id] });
          }}
        />
      )}
    </section>
  );
}

function MarkDay({
  group,
  day,
  maxDay,
  onDayChange,
  members,
  existing,
  onClose,
  onSaved,
}: {
  group: { id: string };
  day: string;
  maxDay: string;
  onDayChange: (d: string) => void;
  members: { id: string; name: string }[];
  existing?: { status: string; marks: Record<string, string> };
  onClose: () => void;
  onSaved: () => void;
}) {
  // A new day starts with everyone present: marking the few who missed is the fast path.
  const [marks, setMarks] = useState<Record<string, Mark>>(() =>
    Object.fromEntries(members.map((m) => [m.id, (existing?.marks[m.id] as Mark) ?? "present"])),
  );
  const save = useAction(async (cancelled: boolean) => {
    await call(
      api.PUT("/api/v1/groups/{group_id}/attendance/{day}", {
        params: { path: { group_id: group.id, day } },
        body: cancelled ? { status: "cancelled", marks: [] } : { status: "held", marks: Object.entries(marks).map(([member_id, status]) => ({ member_id, status })) },
      }),
    );
    onSaved();
    notify(cancelled ? "Marked as no class" : "Attendance saved");
    onClose();
  });
  const setAll = (m: Mark) => setMarks(Object.fromEntries(members.map((x) => [x.id, m])));
  const present = Object.values(marks).filter((m) => m === "present").length;
  const saved = existing?.status === "held";

  return (
    <Dialog open onClose={onClose} title="Mark attendance">
      <div className="-mt-1 mb-4 flex flex-wrap items-end justify-between gap-3">
        <Field label="Class on">
          <input
            type="date"
            className="input w-auto"
            value={day}
            max={maxDay}
            onChange={(e) => e.target.value && onDayChange(e.target.value)}
          />
        </Field>
        {members.length > 0 && (
          <span className="flex gap-1">
            <button type="button" className="btn btn-quiet btn-sm" onClick={() => setAll("present")}>
              All present
            </button>
            <button type="button" className="btn btn-quiet btn-sm" onClick={() => setAll("absent")}>
              All absent
            </button>
          </span>
        )}
      </div>
      <p className="mb-3 text-[13px] text-muted">
        {existing?.status === "cancelled"
          ? "This day was marked as no class. Save to record attendance instead."
          : saved
            ? "Already saved. Change anyone and save again."
            : "Everyone starts as present. Tap Absent for anyone who missed class."}
      </p>
      {members.length === 0 ? (
        <p className="py-6 text-center text-muted">No one was in this group on {date(day)}.</p>
      ) : (
        <ul className="-mx-2 max-h-[50vh] overflow-auto">
          {members.map((m) => (
            <li key={m.id} className="flex items-center justify-between gap-3 rounded-md px-2 py-1.5 hover:bg-paper">
              <span>{m.name}</span>
              <Segmented
                label={`${m.name} attendance`}
                value={marks[m.id]}
                onChange={(v) => setMarks({ ...marks, [m.id]: v })}
                options={[
                  { value: "present", label: "Present" },
                  { value: "absent", label: "Absent" },
                ]}
              />
            </li>
          ))}
        </ul>
      )}
      <ErrorNote error={save.error} />
      <div className="mt-5 flex flex-wrap items-center gap-2">
        <button className="btn btn-primary" disabled={save.busy || members.length === 0} onClick={() => save.run(false)}>
          {save.busy ? "Saving…" : `Save · ${present} of ${members.length} present`}
        </button>
        <button className="btn btn-quiet" disabled={save.busy} onClick={() => save.run(true)}>
          No class this day
        </button>
      </div>
    </Dialog>
  );
}

export function MonthPicker({ month, onChange }: { month: string; onChange: (m: string) => void }) {
  return (
    <div className="flex items-center gap-1">
      <button className="btn btn-quiet btn-sm" onClick={() => onChange(shiftMonth(month, -1))} aria-label="Previous month">
        ‹
      </button>
      <span className="num w-[130px] text-center font-medium">{monthLabel(month)}</span>
      <button className="btn btn-quiet btn-sm" onClick={() => onChange(shiftMonth(month, 1))} aria-label="Next month" disabled={month >= monthIso()}>
        ›
      </button>
    </div>
  );
}

function monthRange(month: string) {
  const [y, m] = month.split("-").map(Number);
  const last = new Date(y, m, 0).getDate();
  return { from: `${month}-01`, to: `${month}-${String(last).padStart(2, "0")}` };
}

/** Is a roster member in the group on `day`? Not before joining, after being frozen, or in a past freeze. */
function enrolledOn(m: { joined_on: string; left_on?: string | null; pauses: string[][] }, day: string): boolean {
  return m.joined_on <= day && (!m.left_on || m.left_on >= day) && !m.pauses.some(([a, b]) => a < day && day < b);
}
