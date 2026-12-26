"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { FeeEditor, emptyFee, feeToApi } from "@/components/fee-editor";
import { ReminderFields } from "@/components/reminder-fields";
import { ScheduleFields, type Schedule } from "@/components/schedule-fields";
import { ErrorNote, Field, PageHeader, notify, useAction } from "@/components/ui";
import { api, call } from "@/lib/api";
import { useSession } from "@/lib/session";

export default function NewGroupPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const { workingBranch, branches } = useSession();
  const [name, setName] = useState("");
  const [branchId, setBranchId] = useState(workingBranch.id);
  const [fee, setFee] = useState(emptyFee);
  const [reminders, setReminders] = useState<number[]>([]);
  const [schedule, setSchedule] = useState<Schedule>({
    attendance_enabled: true,
    working_days: [1, 2, 3, 4, 5],
    join_policy: "full",
  });

  const create = useAction(async () => {
    const attendance = fee.type === "attendance" || schedule.attendance_enabled;
    const g = await call(
      api.POST("/api/v1/groups", {
        body: {
          branch_id: branchId,
          name,
          fee: feeToApi(fee),
          attendance_enabled: attendance,
          working_days: attendance ? schedule.working_days : [],
          join_policy: schedule.join_policy,
          reminders,
        },
      }),
    );
    qc.invalidateQueries({ queryKey: ["groups"] });
    notify("Group created");
    router.push(`/groups/${g.id}`);
  });

  return (
    <div className="max-w-[720px]">
      <PageHeader title="New group" meta={<Link href="/groups" className="hover:text-ink">Back to groups</Link>} />
      <form
        className="sheet space-y-8 p-6 sm:p-8"
        onSubmit={(e) => {
          e.preventDefault();
          create.run();
        }}
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Group name">
            <input className="input" required value={name} onChange={(e) => setName(e.target.value)} autoFocus />
          </Field>
          {branches.length > 1 && (
            <Field label="Branch">
              <select className="input" value={branchId} onChange={(e) => setBranchId(e.target.value)}>
                {branches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name}
                  </option>
                ))}
              </select>
            </Field>
          )}
        </div>

        <FeeEditor value={fee} onChange={setFee} />

        <ReminderFields value={reminders} onChange={setReminders} dueDay={fee.type === "fixed" && fee.recurrence !== "one_time" ? Number(fee.dueDay) : undefined} />

        <ScheduleFields
          value={schedule}
          onChange={setSchedule}
          forceAttendance={fee.type === "attendance"}
          recurring={fee.type === "fixed" && fee.recurrence !== "one_time"}
        />

        <ErrorNote error={create.error} />
        <button className="btn btn-primary" disabled={create.busy}>
          {create.busy ? "Creating…" : "Create group"}
        </button>
      </form>
    </div>
  );
}
