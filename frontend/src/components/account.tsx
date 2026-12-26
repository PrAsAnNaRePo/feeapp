"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ErrorNote, Field, notify, useAction } from "@/components/ui";
import { api, call, tokens } from "@/lib/api";
import { date, money } from "@/lib/format";
import { useSession } from "@/lib/session";

/** Who's signed in, a password change, and Sign out. Owners and teachers both use it. */
export function Account() {
  const { me } = useSession();
  const router = useRouter();
  const qc = useQueryClient();
  return (
    <div className="space-y-4">
      <section className="sheet space-y-4 p-7">
        <div>
          <p className="font-medium">{me.admin.name}</p>
          <p className="text-muted">{me.admin.email}</p>
        </div>
        <p className="text-muted">
          {me.org.name} · {me.admin.role === "teacher" ? "Teacher" : "Owner"}
        </p>
        <button
          className="btn btn-quiet -ml-3"
          onClick={() => {
            tokens.clear();
            qc.clear();
            router.replace("/login");
          }}
        >
          Sign out
        </button>
      </section>
      {me.admin.role === "owner" && <Subscription />}
      <ChangePassword />
    </div>
  );
}

/** What the center pays for FeeLink. Owners only; teachers never see amounts. */
function Subscription() {
  const sub = useQuery({ queryKey: ["subscription"], queryFn: () => call(api.GET("/api/v1/subscription")) });
  if (!sub.data) return null;
  const s = sub.data;
  return (
    <section className="sheet space-y-1.5 p-7">
      <h2 className="font-semibold">Subscription</h2>
      <p>
        {s.status === "overdue" ? (
          <span className="font-medium text-warn">Overdue</span>
        ) : s.status === "suspended" ? (
          <span className="text-faint">Suspended</span>
        ) : (
          <span className="font-medium text-accent">Active</span>
        )}
        <span className="text-muted">
          {" "}
          · {money(s.price_paise, { short: true })} a month ·{" "}
          {s.status === "overdue" ? `payment was due ${date(s.next_due_on)}` : `next payment due ${date(s.next_due_on)}`}
        </span>
      </p>
    </section>
  );
}

function ChangePassword() {
  const [form, setForm] = useState({ current: "", next: "" });
  const save = useAction(async () => {
    await call(api.POST("/api/v1/auth/password", { body: { current_password: form.current, new_password: form.next } }));
    setForm({ current: "", next: "" });
    notify("Password changed");
  });
  return (
    <form
      className="sheet space-y-4 p-7"
      onSubmit={(e) => {
        e.preventDefault();
        save.run();
      }}
    >
      <h2 className="font-semibold">Change password</h2>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Current password">
          <input
            type="password"
            className="input"
            required
            autoComplete="current-password"
            value={form.current}
            onChange={(e) => setForm({ ...form, current: e.target.value })}
          />
        </Field>
        <Field label="New password" hint="At least 8 characters.">
          <input
            type="password"
            className="input"
            required
            minLength={8}
            maxLength={128}
            autoComplete="new-password"
            value={form.next}
            onChange={(e) => setForm({ ...form, next: e.target.value })}
          />
        </Field>
      </div>
      <ErrorNote error={save.error} />
      <button className="btn btn-primary" disabled={save.busy}>
        {save.busy ? "Saving…" : "Change password"}
      </button>
    </form>
  );
}
