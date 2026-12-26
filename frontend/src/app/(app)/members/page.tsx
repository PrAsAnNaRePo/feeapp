"use client";

import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { Pager } from "@/components/pager";
import { Dialog, Empty, ErrorNote, Field, Loading, Money, PageHeader, notify, useAction } from "@/components/ui";
import { api, call, download, type Schemas } from "@/lib/api";
import { phone } from "@/lib/format";
import { useBranchParam, useSession } from "@/lib/session";
import { useUrlState } from "@/lib/url-state";

type Member = Schemas["MemberOut"];
const PAGE_SIZE = 50;

export default function MembersPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Members />
    </Suspense>
  );
}

function Members() {
  const url = useUrlState();
  const branch = useBranchParam();
  const page = Number(url.get("page") ?? 1);
  const groupId = url.get("group") ?? undefined;
  const [q, setQ] = useState(url.get("q") ?? "");
  const [editing, setEditing] = useState<Member | "new" | null>(null);
  const [importing, setImporting] = useState(false);

  useEffect(() => {
    const t = setTimeout(() => url.get("q") !== (q || null) && url.set({ q: q || null, page: null }), 300);
    return () => clearTimeout(t);
  }, [q, url]);

  const groups = useQuery({
    queryKey: ["groups", branch],
    queryFn: () => call(api.GET("/api/v1/groups", { params: { query: branch } })),
  });
  const members = useQuery({
    queryKey: ["members", { branch, page, q: url.get("q"), groupId }],
    queryFn: () =>
      call(
        api.GET("/api/v1/members", {
          params: { query: { ...branch, q: url.get("q") || undefined, group_id: groupId, page, page_size: PAGE_SIZE } },
        }),
      ),
    placeholderData: keepPreviousData,
  });

  return (
    <>
      <PageHeader title="Members" meta={members.data ? `${members.data.total} ${members.data.total === 1 ? "member" : "members"}` : " "}>
        <button className="btn btn-quiet" onClick={() => setImporting(true)}>
          Import
        </button>
        <button
          className="btn btn-quiet"
          onClick={() => download("/members/export", { ...branch, group_id: groupId, q: url.get("q") ?? undefined }).catch((e) => notify(e.message))}
        >
          Export
        </button>
        <button className="btn btn-primary" onClick={() => setEditing("new")}>
          Add member
        </button>
      </PageHeader>

      <div className="mb-4 flex flex-wrap gap-3">
        <input
          type="search"
          className="input w-full sm:w-72"
          placeholder="Search name or phone"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          aria-label="Search members"
        />
        <select
          className="input w-full sm:w-56"
          aria-label="Filter by group"
          value={groupId ?? ""}
          onChange={(e) => url.set({ group: e.target.value || null, page: null })}
        >
          <option value="">All groups</option>
          {groups.data?.map((g) => (
            <option key={g.id} value={g.id}>
              {g.name}
            </option>
          ))}
        </select>
      </div>

      <section className="sheet p-2">
        {members.isPending ? (
          <Loading />
        ) : members.isError ? (
          <Empty title="Couldn't load members">{members.error.message}</Empty>
        ) : members.data.items.length === 0 ? (
          <Empty title={url.get("q") || groupId ? "No matches" : "No members yet"}>
            {url.get("q") || groupId ? "Try another search." : "Add members one by one, or import a whole batch from Excel."}
          </Empty>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="ledger">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Mobile</th>
                    <th>Groups</th>
                    <th>Guardian</th>
                    <th className="r">Due</th>
                    <th className="r">Collected</th>
                  </tr>
                </thead>
                <tbody>
                  {members.data.items.map((m) => (
                    <tr key={m.id} data-href tabIndex={0} onClick={() => setEditing(m)} onKeyDown={(e) => e.key === "Enter" && setEditing(m)}>
                      <td className="whitespace-nowrap font-medium">{m.name}</td>
                      <td className="num whitespace-nowrap">{phone(m.phone)}</td>
                      <td className="max-w-[220px] truncate text-muted">{m.groups.map((g) => g.name).join(", ") || "None"}</td>
                      <td className="text-muted">{m.guardian_name}</td>
                      <td className="r">
                        <Money paise={m.total_due_paise} className={m.total_due_paise ? "font-medium" : "text-faint"} />
                      </td>
                      <td className="r"><Money paise={m.total_collected_paise} className="text-muted" /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pager page={page} pageSize={PAGE_SIZE} total={members.data.total} onPage={(p) => url.set({ page: String(p) })} />
          </>
        )}
      </section>

      {editing && <MemberDialog key={editing === "new" ? "new" : editing.id} member={editing} onClose={() => setEditing(null)} />}
      {importing && <ImportDialog onClose={() => setImporting(false)} />}
    </>
  );
}

// ---- add / edit -------------------------------------------------------------------------

/** Mounted only while open (keyed per member), so its state always starts fresh. */
function MemberDialog({ member, onClose }: { member: Member | "new"; onClose: () => void }) {
  const qc = useQueryClient();
  const { workingBranch, branches } = useSession();
  const fields = useQuery({ queryKey: ["custom-fields"], queryFn: () => call(api.GET("/api/v1/custom-fields")) });
  const existing = member !== "new" ? member : null;
  const [form, setForm] = useState({
    branch_id: existing?.branch_id ?? workingBranch.id,
    name: existing?.name ?? "",
    phone: existing?.phone.replace(/^\+91/, "") ?? "",
    guardian_name: existing?.guardian_name ?? "",
    guardian_phone: existing?.guardian_phone?.replace(/^\+91/, "") ?? "",
    email: existing?.email ?? "",
    custom: Object.fromEntries(Object.entries(existing?.custom_fields ?? {}).map(([k, v]) => [k, String(v)])) as Record<string, string>,
  });
  const [confirmArchive, setConfirmArchive] = useState(false);

  const done = (msg: string) => {
    qc.invalidateQueries({ queryKey: ["members"] });
    notify(msg);
    onClose();
  };
  const save = useAction(async () => {
    const body = {
      name: form.name,
      phone: form.phone,
      guardian_name: form.guardian_name || null,
      guardian_phone: form.guardian_phone || null,
      email: form.email || null,
      // Empty string clears a value; the API validates types and required fields.
      custom_fields: Object.fromEntries(Object.entries(form.custom).map(([k, v]) => [k, v === "" ? null : v])),
    };
    if (existing) {
      await call(api.PATCH("/api/v1/members/{member_id}", { params: { path: { member_id: existing.id } }, body }));
      done("Member updated");
    } else {
      await call(api.POST("/api/v1/members", { body: { ...body, branch_id: form.branch_id } }));
      done("Member added");
    }
  });
  const archive = useAction(async () => {
    await call(api.DELETE("/api/v1/members/{member_id}", { params: { path: { member_id: existing!.id } } }));
    done("Member archived");
  });
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setForm({ ...form, [k]: e.target.value });

  return (
    <Dialog open onClose={onClose} title={existing ? existing.name : "Add member"}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          save.run();
        }}
      >
        {!existing && branches.length > 1 && (
          <Field label="Branch">
            <select className="input" value={form.branch_id} onChange={set("branch_id")}>
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </select>
          </Field>
        )}
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Name">
            <input className="input" required value={form.name} onChange={set("name")} autoFocus={!existing} />
          </Field>
          <Field label="Mobile">
            <input className="input num" required inputMode="tel" value={form.phone} onChange={set("phone")} placeholder="10-digit mobile number" />
          </Field>
          <Field label="Guardian name (optional)">
            <input className="input" value={form.guardian_name} onChange={set("guardian_name")} />
          </Field>
          <Field label="Guardian mobile (optional)" hint="Payment links go here when set.">
            <input className="input num" inputMode="tel" value={form.guardian_phone} onChange={set("guardian_phone")} />
          </Field>
          <Field label="Parent's email (optional)" hint="Parents sign in with this to see attendance." className="sm:col-span-2">
            <input className="input" type="email" value={form.email} onChange={set("email")} />
          </Field>
          {fields.data?.map((f) => (
            <Field key={f.id} label={f.label + (f.required ? "" : " (optional)")}>
              {f.type === "select" ? (
                <select
                  className="input"
                  required={f.required}
                  value={form.custom[f.key] ?? ""}
                  onChange={(e) => setForm({ ...form, custom: { ...form.custom, [f.key]: e.target.value } })}
                >
                  <option value="">Choose</option>
                  {f.options?.map((o) => (
                    <option key={o}>{o}</option>
                  ))}
                </select>
              ) : (
                <input
                  className="input"
                  required={f.required}
                  type={f.type === "date" ? "date" : "text"}
                  inputMode={f.type === "number" ? "decimal" : undefined}
                  value={form.custom[f.key] ?? ""}
                  onChange={(e) => setForm({ ...form, custom: { ...form.custom, [f.key]: e.target.value } })}
                />
              )}
            </Field>
          ))}
        </div>
        <ErrorNote error={save.error ?? archive.error} />
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <button className="btn btn-primary" disabled={save.busy}>
            {save.busy ? "Saving…" : existing ? "Save changes" : "Add member"}
          </button>
          {existing && (
            <Link href={`/transactions?member=${existing.id}`} className="btn btn-quiet">
              View fees
            </Link>
          )}
          {existing &&
            (confirmArchive ? (
              <span className="ml-auto flex items-center gap-1">
                <button type="button" className="btn btn-danger btn-sm" disabled={archive.busy} onClick={() => archive.run()}>
                  Archive and remove from groups
                </button>
                <button type="button" className="btn btn-quiet btn-sm" onClick={() => setConfirmArchive(false)}>
                  Keep
                </button>
              </span>
            ) : (
              <button type="button" className="btn btn-danger btn-sm ml-auto" onClick={() => setConfirmArchive(true)}>
                Archive
              </button>
            ))}
        </div>
      </form>
    </Dialog>
  );
}

// ---- Excel import -------------------------------------------------------------------------

type Report = {
  total_rows: number;
  valid_rows: number;
  created: number;
  committed: boolean;
  skipped: { row: number; name: string; reason: string }[];
  errors: { row: number; messages: string[] }[];
};

function ImportDialog({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const { workingBranch, branches } = useSession();
  const [branchId, setBranchId] = useState(workingBranch.id);
  const [file, setFile] = useState<File | null>(null);
  const [report, setReport] = useState<Report | null>(null);

  const upload = useAction(async (dryRun: boolean) => {
    const body = new FormData();
    body.append("file", file!);
    const r = (await call(
      api.POST("/api/v1/members/import", {
        params: { query: { branch_id: branchId, dry_run: dryRun } },
        body: body as unknown as never,
        bodySerializer: (b) => b as unknown as FormData,
      }),
    )) as Report;
    setReport(r);
    if (r.committed) {
      qc.invalidateQueries({ queryKey: ["members"] });
      qc.invalidateQueries({ queryKey: ["dues"] });
      notify(`${r.created} members imported`);
      onClose();
    }
  });

  return (
    <Dialog open onClose={onClose} title="Import from Excel">
      <div className="space-y-5">
        <ol className="list-decimal space-y-1 pl-5 text-muted">
          <li>
            <button className="font-medium text-accent hover:text-accent-deep" onClick={() => download("/members/import/template").catch((e) => notify(e.message))}>
              Download the template
            </button>{" "}
            and fill one member per row.
          </li>
          <li>Upload it here. We check every row before anything is saved.</li>
        </ol>
        {branches.length > 1 && (
          <Field label="Import into">
            <select className="input" value={branchId} onChange={(e) => setBranchId(e.target.value)}>
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </select>
          </Field>
        )}
        <Field label="Filled template (.xlsx)">
          <input
            type="file"
            accept=".xlsx"
            className="block w-full text-[13px] file:mr-3 file:rounded-md file:border-0 file:bg-band file:px-3 file:py-2 file:font-medium file:text-ink"
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null);
              setReport(null);
            }}
          />
        </Field>

        {report && (
          <div className="rounded-xl bg-paper p-4">
            <p className="font-medium">
              {report.valid_rows} of {report.total_rows} rows ready
              {report.skipped.length > 0 && <span className="font-normal text-muted"> · {report.skipped.length} already exist and will be skipped</span>}
            </p>
            {report.errors.length > 0 && (
              <>
                <p className="mt-1 text-warn">Fix these rows in the sheet and upload again:</p>
                <ul className="mt-2 max-h-48 space-y-1 overflow-auto text-[13px]">
                  {report.errors.map((e) => (
                    <li key={e.row}>
                      <span className="num font-medium">Row {e.row}:</span> {e.messages.join("; ")}
                    </li>
                  ))}
                </ul>
              </>
            )}
          </div>
        )}
        <ErrorNote error={upload.error} />

        <div className="flex gap-2">
          {report && report.errors.length === 0 && report.valid_rows > 0 ? (
            <button className="btn btn-primary" disabled={upload.busy} onClick={() => upload.run(false)}>
              {upload.busy ? "Importing…" : `Import ${report.valid_rows} members`}
            </button>
          ) : (
            <button className="btn btn-primary" disabled={!file || upload.busy} onClick={() => upload.run(true)}>
              {upload.busy ? "Checking…" : "Check file"}
            </button>
          )}
        </div>
      </div>
    </Dialog>
  );
}
