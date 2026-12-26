"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Dialog, Empty, ErrorNote, Field, Loading, Switch, notify, useAction } from "@/components/ui";
import { api, call, type Schemas } from "@/lib/api";
import { date } from "@/lib/format";
import { useSession } from "@/lib/session";

type Teacher = Schemas["TeacherOut"];
type Group = Schemas["GroupOut"];

/** Settings > Teachers: logins that only mark attendance for the groups they're given. */
export function Teachers() {
  const teachers = useQuery({ queryKey: ["teachers"], queryFn: () => call(api.GET("/api/v1/teachers")) });
  const groups = useQuery({ queryKey: ["groups", "all"], queryFn: () => call(api.GET("/api/v1/groups")) });
  const [editing, setEditing] = useState<Teacher | "new" | null>(null);
  const groupName = new Map(groups.data?.map((g) => [g.id, g.name]));

  return (
    <section className="sheet p-2">
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 pb-2 pt-3">
        <p className="text-muted">Teachers sign in to mark attendance and see members&apos; phone numbers. They never see fees.</p>
        <button className="btn btn-primary" onClick={() => setEditing("new")}>
          Add teacher
        </button>
      </div>
      {teachers.isPending ? (
        <Loading />
      ) : teachers.isError ? (
        <Empty title="Couldn't load teachers">{teachers.error.message}</Empty>
      ) : !teachers.data.length ? (
        <Empty title="No teachers yet">Add one, pick their groups, and share the email and password with them.</Empty>
      ) : (
        <ul className="divide-y divide-rule px-2">
          {teachers.data.map((t) => (
            <li key={t.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-2 py-3">
              <button className="min-w-0 flex-1 text-left" onClick={() => setEditing(t)}>
                <span className={t.active ? "block font-medium" : "block font-medium text-faint"}>{t.name}</span>
                <span className="block truncate text-[13px] text-muted">{t.email}</span>
                <span className="mt-1 block text-[13px] text-ink">
                  {t.group_ids.map((id) => groupName.get(id)).filter(Boolean).join(", ") || <span className="text-muted">No groups yet</span>}
                </span>
              </button>
              <span className="text-[13px] text-muted">{t.last_login_at ? `Last signed in ${date(t.last_login_at.slice(0, 10))}` : "Hasn't signed in"}</span>
              <ActiveSwitch teacher={t} />
            </li>
          ))}
        </ul>
      )}
      {editing && <TeacherDialog teacher={editing === "new" ? null : editing} groups={groups.data ?? []} onClose={() => setEditing(null)} />}
    </section>
  );
}

function ActiveSwitch({ teacher: t }: { teacher: Teacher }) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  // A switch has no room for an error line, so a failure is a toast.
  const toggle = async (active: boolean) => {
    setBusy(true);
    try {
      await call(api.PATCH("/api/v1/teachers/{teacher_id}", { params: { path: { teacher_id: t.id } }, body: { active } }));
      qc.invalidateQueries({ queryKey: ["teachers"] });
      notify(active ? `${t.name} can sign in again` : `${t.name} can no longer sign in`);
    } catch (e) {
      notify(e instanceof Error ? e.message : "Couldn't save that change");
    } finally {
      setBusy(false);
    }
  };
  return <Switch checked={t.active} onChange={toggle} busy={busy} label={`${t.name} can sign in`} />;
}

function TeacherDialog({ teacher, groups, onClose }: { teacher: Teacher | null; groups: Group[]; onClose: () => void }) {
  const qc = useQueryClient();
  const { branches } = useSession();
  const [form, setForm] = useState({ name: teacher?.name ?? "", email: teacher?.email ?? "", password: "" });
  const [picked, setPicked] = useState<Set<string>>(new Set(teacher?.group_ids));
  const save = useAction(async () => {
    const group_ids = [...picked];
    if (teacher) {
      await call(
        api.PATCH("/api/v1/teachers/{teacher_id}", {
          params: { path: { teacher_id: teacher.id } },
          body: { name: form.name, group_ids, ...(form.password ? { password: form.password } : {}) },
        }),
      );
    } else {
      await call(api.POST("/api/v1/teachers", { body: { name: form.name, email: form.email, password: form.password, group_ids } }));
    }
    qc.invalidateQueries({ queryKey: ["teachers"] });
    notify(teacher ? "Teacher saved" : `${form.name} added. Share the email and password with them.`);
    onClose();
  });
  const toggle = (id: string) => {
    const next = new Set(picked);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setPicked(next);
  };
  // Groups under their branch name when the center has more than one branch.
  const sections = branches
    .map((b) => ({ branch: b, groups: groups.filter((g) => g.branch_id === b.id) }))
    .filter((s) => s.groups.length > 0);

  return (
    <Dialog open onClose={onClose} title={teacher ? `Edit ${teacher.name}` : "Add teacher"}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          save.run();
        }}
      >
        <Field label="Name">
          <input className="input" required maxLength={120} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} autoFocus />
        </Field>
        {teacher ? (
          <Field label="Email">
            <input className="input" value={form.email} disabled />
          </Field>
        ) : (
          <Field label="Email">
            <input type="email" className="input" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
          </Field>
        )}
        <Field
          label={teacher ? "New password (optional)" : "Password"}
          hint={teacher ? "Leave blank to keep their current password." : "At least 8 characters. They can change it after signing in."}
        >
          <input
            type="text"
            className="input"
            required={!teacher}
            minLength={8}
            maxLength={128}
            autoComplete="off"
            value={form.password}
            onChange={(e) => setForm({ ...form, password: e.target.value })}
          />
        </Field>
        <div>
          <p className="text-[13px] font-medium">Groups they mark attendance for</p>
          {groups.length === 0 ? (
            <p className="mt-2 text-[13px] text-muted">No groups yet. Create a group first.</p>
          ) : (
            <div className="mt-2 max-h-[260px] space-y-3 overflow-auto rounded-xl border border-rule p-2">
              {sections.map((s) => (
                <div key={s.branch.id}>
                  {branches.length > 1 && <p className="px-2 pb-1 pt-1 text-[12px] text-muted">{s.branch.name}</p>}
                  <ul>
                    {s.groups.map((g) => (
                      <li key={g.id}>
                        <label className="flex cursor-pointer items-center gap-2.5 rounded-md px-2 py-1.5 hover:bg-band">
                          <input type="checkbox" className="h-4 w-4 shrink-0 accent-check" checked={picked.has(g.id)} onChange={() => toggle(g.id)} />
                          <span className="min-w-0 flex-1 truncate">{g.name}</span>
                          {(!g.attendance_enabled || !g.active) && (
                            <span className="shrink-0 text-[12px] text-muted">{!g.active ? "Inactive" : "Attendance off"}</span>
                          )}
                        </label>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          )}
        </div>
        <ErrorNote error={save.error} />
        <button className="btn btn-primary" disabled={save.busy}>
          {save.busy ? "Saving…" : teacher ? "Save" : "Add teacher"}
        </button>
      </form>
    </Dialog>
  );
}
