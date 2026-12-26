"use client";

import { Field, cx } from "@/components/ui";
import { WEEKDAYS } from "@/lib/groups";

export type Schedule = {
  attendance_enabled: boolean;
  working_days: number[];
  join_policy: "full" | "prorated" | "next_cycle";
};

export function ScheduleFields({
  value: s,
  onChange,
  forceAttendance,
  recurring,
}: {
  value: Schedule;
  onChange: (s: Schedule) => void;
  forceAttendance?: boolean;
  recurring?: boolean;
}) {
  const set = (patch: Partial<Schedule>) => onChange({ ...s, ...patch });
  const attendance = forceAttendance || s.attendance_enabled;
  return (
    <div className="space-y-5">
      {recurring && (
        <Field label="When someone joins mid-month">
          <select className="input sm:max-w-sm" value={s.join_policy} onChange={(e) => set({ join_policy: e.target.value as Schedule["join_policy"] })}>
            <option value="full">Charge the full month</option>
            <option value="prorated">Charge for the days left</option>
            <option value="next_cycle">Start from next month</option>
          </select>
        </Field>
      )}

      <div className="space-y-3">
        <label className="flex items-center gap-2.5">
          <input
            type="checkbox"
            className="h-4 w-4 accent-check"
            checked={attendance}
            disabled={forceAttendance}
            onChange={(e) => set({ attendance_enabled: e.target.checked })}
          />
          Track attendance{forceAttendance && <span className="text-muted"> (needed for billing by attendance)</span>}
        </label>
        {attendance && (
          <fieldset>
            <legend className="mb-2 text-[13px] font-medium">Class days</legend>
            <div className="flex flex-wrap gap-1.5">
              {WEEKDAYS.map((d) => {
                const on = s.working_days.includes(d.n);
                return (
                  <button
                    key={d.n}
                    type="button"
                    aria-pressed={on}
                    onClick={() => set({ working_days: on ? s.working_days.filter((x) => x !== d.n) : [...s.working_days, d.n].sort() })}
                    className={cx(
                      "h-9 w-12 rounded-lg text-[13px] font-medium transition-colors",
                      on ? "bg-accent text-accent-ink" : "bg-paper text-muted hover:bg-band hover:text-ink",
                    )}
                  >
                    {d.short}
                  </button>
                );
              })}
            </div>
          </fieldset>
        )}
      </div>
    </div>
  );
}
