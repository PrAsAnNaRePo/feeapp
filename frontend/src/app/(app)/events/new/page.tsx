"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { MemberPicker } from "@/components/member-picker";
import { AmountInput, ErrorNote, Field, PageHeader, notify, useAction } from "@/components/ui";
import { api, call } from "@/lib/api";
import { toPaise, todayIso } from "@/lib/format";
import { useSession } from "@/lib/session";

export default function NewEventPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const { workingBranch, branches } = useSession();
  const [form, setForm] = useState({ branch_id: workingBranch.id, title: "", description: "", event_date: todayIso(), amount: "" });
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [sendLinks, setSendLinks] = useState(true);

  const create = useAction(async () => {
    const amount_paise = toPaise(form.amount);
    if (!amount_paise) throw new Error("Enter a valid amount");
    const e = await call(
      api.POST("/api/v1/events", {
        body: { branch_id: form.branch_id, title: form.title, description: form.description || null, event_date: form.event_date, amount_paise },
      }),
    );
    let note = "Event created";
    if (picked.size) {
      try {
        const r = await call(
          api.POST("/api/v1/events/{event_id}/invite", { params: { path: { event_id: e.id } }, body: { member_ids: [...picked], send_links: sendLinks } }),
        );
        note = `Event created, ${r.invited} invited`;
      } catch (err) {
        // The event exists either way; inviting can be retried from its page.
        note = `Event created, but inviting failed: ${err instanceof Error ? err.message : "try again from the event"}`;
      }
    }
    ["events", "dues", "dashboard"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
    notify(note);
    router.push(`/events/${e.id}`);
  });

  return (
    <div className="max-w-[760px]">
      <PageHeader title="New event" meta={<Link href="/events" className="hover:text-ink">Back to events</Link>} />
      <form
        className="sheet space-y-8 p-6 sm:p-8"
        onSubmit={(e) => {
          e.preventDefault();
          create.run();
        }}
      >
        <div className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Event">
              <input className="input" required value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} maxLength={200} autoFocus />
            </Field>
            {branches.length > 1 && (
              <Field label="Branch">
                <select
                  className="input"
                  value={form.branch_id}
                  onChange={(e) => {
                    setForm({ ...form, branch_id: e.target.value });
                    setPicked(new Set()); // members belong to one branch
                  }}
                >
                  {branches.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name}
                    </option>
                  ))}
                </select>
              </Field>
            )}
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Date">
              <input type="date" className="input" required value={form.event_date} onChange={(e) => setForm({ ...form, event_date: e.target.value })} />
            </Field>
            <Field label="Fee per member">
              <AmountInput value={form.amount} onChange={(amount) => setForm({ ...form, amount })} required placeholder="0.00" />
            </Field>
          </div>
          <Field label="Details (optional)">
            <textarea className="input" rows={2} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} maxLength={1000} />
          </Field>
        </div>

        <div>
          <h2 className="font-semibold">Who&apos;s invited</h2>
          <p className="mb-3 mt-1 text-[13px] text-muted">Search or filter by group, then tick who to invite. You can invite more later.</p>
          <MemberPicker branchId={form.branch_id} selected={picked} onChange={setPicked} />
        </div>

        <div className="space-y-4">
          <label className="flex items-center gap-2.5 text-[13px]">
            <input type="checkbox" className="h-4 w-4 accent-check" checked={sendLinks} onChange={(e) => setSendLinks(e.target.checked)} />
            Send payment links to the invited members now
          </label>
          <ErrorNote error={create.error} />
          <div className="flex flex-wrap items-center gap-3">
            <button className="btn btn-primary" disabled={create.busy}>
              {create.busy ? "Creating…" : picked.size ? `Create and invite ${picked.size}` : "Create event"}
            </button>
            <span className="text-[13px] text-muted">
              <span className="num font-medium text-ink">{picked.size}</span> {picked.size === 1 ? "member" : "members"} picked
            </span>
          </div>
        </div>
      </form>
    </div>
  );
}
