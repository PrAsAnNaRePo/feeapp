"use client";

import { DayPicker, ordinal } from "@/components/day-picker";

/** The group's payment-link reminder days (days of the month, at most two). */
export function ReminderFields({ value, onChange, dueDay }: { value: number[]; onChange: (days: number[]) => void; dueDay?: number }) {
  return (
    <div className="sm:max-w-[340px]">
      <DayPicker
        label="Payment link reminders"
        value={value}
        onChange={onChange}
        max={2}
        marked={dueDay}
        markedNote={dueDay ? `due day (${ordinal(dueDay)})` : undefined}
        limitNote="You can pick up to 2 reminder days."
        empty="No reminders"
      />
    </div>
  );
}
