"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Account } from "@/components/account";
import { ExpenseCategories } from "@/components/expenses";
import { Teachers } from "@/components/teachers";
import { Dialog, ErrorNote, Field, Loading, PageHeader, Segmented, notify, useAction } from "@/components/ui";
import { api, call, type Schemas } from "@/lib/api";
import { useSession } from "@/lib/session";

type Tab = "branch" | "fields" | "expenses" | "teachers" | "account";
const TABS: Tab[] = ["branch", "fields", "expenses", "teachers", "account"];

export default function SettingsPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Settings />
    </Suspense>
  );
}

function Settings() {
  const asked = useSearchParams().get("tab") as Tab;
  const [tab, setTab] = useState<Tab>(TABS.includes(asked) ? asked : "branch");
  return (
    <div className="max-w-[760px]">
      <PageHeader title="Settings" />
      <div className="-mx-4 mb-5 overflow-x-auto px-4">
        <Segmented
          label="Settings sections"
          value={tab}
          onChange={setTab}
          options={[
            { value: "branch", label: "Branches" },
            { value: "fields", label: "Member fields" },
            { value: "expenses", label: "Expense categories" },
            { value: "teachers", label: "Teachers" },
            { value: "account", label: "Account" },
          ]}
        />
      </div>
      {tab === "branch" && <BranchSettings />}
      {tab === "fields" && <CustomFields />}
      {tab === "expenses" && <ExpenseCategories />}
      {tab === "teachers" && <Teachers />}
      {tab === "account" && <Account />}
    </div>
  );
}

// ---- branches -------------------------------------------------------------------------------

function BranchSettings() {
  const { branches, workingBranch } = useSession();
  const [id, setId] = useState(workingBranch.id);
  const [adding, setAdding] = useState(false);
  const branch = branches.find((b) => b.id === id) ?? branches[0];

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        {branches.length > 1 && (
          <select className="input w-auto" aria-label="Branch to edit" value={branch.id} onChange={(e) => setId(e.target.value)}>
            {branches.map((b) => (
              <option key={b.id} value={b.id}>
                {b.name}
              </option>
            ))}
          </select>
        )}
        <button className="btn btn-quiet" onClick={() => setAdding(true)}>
          Add branch
        </button>
      </div>
      <BranchForm key={branch.id} branch={branch} />
      {adding && <AddBranch onClose={() => setAdding(false)} />}
    </>
  );
}

function fy(): string {
  const d = new Date();
  const start = d.getMonth() >= 3 ? d.getFullYear() : d.getFullYear() - 1;
  return `${String(start % 100).padStart(2, "0")}-${String((start + 1) % 100).padStart(2, "0")}`;
}

function BranchForm({ branch }: { branch: Schemas["BranchOut"] }) {
  const qc = useQueryClient();
  const [f, setF] = useState({
    name: branch.name,
    legal_name: branch.legal_name ?? "",
    address: branch.address ?? "",
    gstin: branch.gstin ?? "",
    gst_pricing: branch.gst_pricing,
    invoice_prefix: branch.invoice_prefix,
    auto_send_links: branch.auto_send_links,
  });
  const save = useAction(async () => {
    await call(
      api.PATCH("/api/v1/branches/{branch_id}", {
        params: { path: { branch_id: branch.id } },
        body: { ...f, legal_name: f.legal_name || null, address: f.address || null, gstin: f.gstin || null },
      }),
    );
    qc.invalidateQueries({ queryKey: ["me"] });
    notify("Branch saved");
  });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
    setF({ ...f, [k]: e.target.value });

  return (
    <form
      className="sheet space-y-7 p-7"
      onSubmit={(e) => {
        e.preventDefault();
        save.run();
      }}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Branch name">
          <input className="input" required value={f.name} onChange={set("name")} />
        </Field>
        <Field label="Invoice prefix" hint={`Numbers look like ${f.invoice_prefix.toUpperCase() || "MAIN"}/${fy()}/00001.`}>
          <input className="input uppercase" required maxLength={4} value={f.invoice_prefix} onChange={set("invoice_prefix")} />
        </Field>
      </div>

      <div className="space-y-4">
        <h2 className="font-semibold">On receipts and invoices</h2>
        <Field label="Legal name" hint="Leave empty to use the center's name.">
          <input className="input" value={f.legal_name} onChange={set("legal_name")} />
        </Field>
        <Field label="Address">
          <textarea className="input" rows={2} value={f.address} onChange={set("address")} maxLength={500} />
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="GSTIN" hint="Only if GST-registered. Then we issue tax invoices.">
            <input className="input uppercase" maxLength={15} value={f.gstin} onChange={set("gstin")} />
          </Field>
          {f.gstin && (
            <Field label="Fees you enter are">
              <select className="input" value={f.gst_pricing} onChange={set("gst_pricing")}>
                <option value="inclusive">Including GST</option>
                <option value="exclusive">Before GST (18% is added)</option>
              </select>
            </Field>
          )}
        </div>
      </div>

      <div className="space-y-2">
        <h2 className="font-semibold">Payments</h2>
        <label className="flex items-center gap-2.5">
          <input
            type="checkbox"
            className="h-4 w-4 accent-check"
            checked={f.auto_send_links}
            onChange={(e) => setF({ ...f, auto_send_links: e.target.checked })}
          />
          Send payment links on WhatsApp automatically, 3 days before fees are due
        </label>
        <p className="text-[13px] text-muted">
          Online payments: {branch.has_payment_account ? "connected to Cashfree." : "not set up yet."}
        </p>
      </div>

      <ErrorNote error={save.error} />
      <button className="btn btn-primary" disabled={save.busy}>
        {save.busy ? "Saving…" : "Save"}
      </button>
    </form>
  );
}

function AddBranch({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const save = useAction(async () => {
    await call(api.POST("/api/v1/branches", { body: { name } }));
    qc.invalidateQueries({ queryKey: ["me"] });
    notify("Branch added");
    onClose();
  });
  return (
    <Dialog open onClose={onClose} title="Add branch">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          save.run();
        }}
      >
        <Field label="Branch name">
          <input className="input" required value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <ErrorNote error={save.error} />
        <button className="btn btn-primary" disabled={save.busy}>
          Add branch
        </button>
      </form>
    </Dialog>
  );
}

// ---- custom member fields -----------------------------------------------------------------------

const TYPE_LABEL: Record<string, string> = { text: "Text", number: "Number", date: "Date", select: "Choice" };

function EditField({ field, onDone }: { field: Schemas["CustomFieldOut"]; onDone: () => void }) {
  const qc = useQueryClient();
  const [label, setLabel] = useState(field.label);
  const [options, setOptions] = useState(field.options?.join(", ") ?? "");
  const [required, setRequired] = useState(field.required);
  const save = useAction(async () => {
    await call(
      api.PATCH("/api/v1/custom-fields/{field_id}", {
        params: { path: { field_id: field.id } },
        body: {
          label,
          required,
          ...(field.type === "select" ? { options: options.split(",").map((o) => o.trim()).filter(Boolean) } : {}),
        },
      }),
    );
    qc.invalidateQueries({ queryKey: ["custom-fields"] });
    notify("Field updated");
    onDone();
  });
  return (
    <form
      className="space-y-3 rounded-xl bg-paper p-4"
      onSubmit={(e) => {
        e.preventDefault();
        save.run();
      }}
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Name">
          <input className="input" required value={label} onChange={(e) => setLabel(e.target.value)} autoFocus />
        </Field>
        <div>
          <p className="mb-1.5 text-[13px] font-medium">Type</p>
          <p className="flex h-9 items-center">{TYPE_LABEL[field.type]}</p>
          <p className="mt-1.5 text-[12px] text-muted">The type can&apos;t be changed.</p>
        </div>
        {field.type === "select" && (
          <Field label="Choices" hint="Separate choices with commas." className="sm:col-span-2">
            <input className="input" required value={options} onChange={(e) => setOptions(e.target.value)} />
          </Field>
        )}
      </div>
      <label className="flex items-center gap-2.5 text-[13px]">
        <input type="checkbox" className="h-4 w-4 accent-check" checked={required} onChange={(e) => setRequired(e.target.checked)} />
        Required for every member
      </label>
      <ErrorNote error={save.error} />
      <div className="flex gap-2">
        <button className="btn btn-primary btn-sm" disabled={save.busy}>
          {save.busy ? "Saving…" : "Save"}
        </button>
        <button type="button" className="btn btn-quiet btn-sm" onClick={onDone}>
          Cancel
        </button>
      </div>
    </form>
  );
}

function CustomFields() {
  const qc = useQueryClient();
  const fields = useQuery({ queryKey: ["custom-fields"], queryFn: () => call(api.GET("/api/v1/custom-fields")) });
  const [form, setForm] = useState({ label: "", type: "text" as Schemas["CustomFieldType"], options: "", required: false });
  const add = useAction(async () => {
    const key = form.label.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").replace(/^(\d)/, "f_$1").slice(0, 40) || "field";
    await call(
      api.POST("/api/v1/custom-fields", {
        body: {
          key,
          label: form.label,
          type: form.type,
          required: form.required,
          options: form.type === "select" ? form.options.split(",").map((o) => o.trim()).filter(Boolean) : null,
          position: fields.data?.length ?? 0,
        },
      }),
    );
    qc.invalidateQueries({ queryKey: ["custom-fields"] });
    setForm({ label: "", type: "text", options: "", required: false });
    notify("Field added");
  });
  const remove = useAction(async (id: string) => {
    await call(api.DELETE("/api/v1/custom-fields/{field_id}", { params: { path: { field_id: id } } }));
    qc.invalidateQueries({ queryKey: ["custom-fields"] });
  });
  const [editing, setEditing] = useState<string | null>(null);

  return (
    <section className="sheet p-7">
      <p className="mb-5 text-muted">Extra details you keep for every member. They appear in the member form and the Excel template.</p>
      {fields.isPending ? (
        <Loading />
      ) : fields.data?.length ? (
        <ul className="mb-6 divide-y divide-rule">
          {fields.data.map((f) =>
            editing === f.id ? (
              <li key={f.id} className="py-3">
                <EditField field={f} onDone={() => setEditing(null)} />
              </li>
            ) : (
            <li key={f.id} className="flex items-center justify-between gap-3 py-3">
              <span>
                <span className="font-medium">{f.label}</span>
                <span className="text-muted">
                  {" "}· {TYPE_LABEL[f.type]}
                  {f.options && `: ${f.options.join(", ")}`}
                  {f.required && " · required"}
                </span>
              </span>
              <span className="flex shrink-0 gap-1">
                <button className="btn btn-quiet btn-sm" onClick={() => setEditing(f.id)}>
                  Edit
                </button>
                <button className="btn btn-quiet btn-sm text-muted" disabled={remove.busy} onClick={() => remove.run(f.id)}>
                  Remove
                </button>
              </span>
            </li>
            ),
          )}
        </ul>
      ) : (
        <p className="mb-6 text-faint">No extra fields yet.</p>
      )}
      <form
        className="grid items-end gap-3 sm:grid-cols-[1.4fr_1fr_auto]"
        onSubmit={(e) => {
          e.preventDefault();
          add.run();
        }}
      >
        <Field label="New field">
          <input className="input" required value={form.label} onChange={(e) => setForm({ ...form, label: e.target.value })} />
        </Field>
        <Field label="Type">
          <select className="input" value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value as typeof form.type })}>
            <option value="text">Text</option>
            <option value="number">Number</option>
            <option value="date">Date</option>
            <option value="select">Choice</option>
          </select>
        </Field>
        <button className="btn btn-primary" disabled={add.busy}>
          Add
        </button>
        {form.type === "select" && (
          <Field label="Choices" hint="Separate choices with commas." className="sm:col-span-3">
            <input className="input" required value={form.options} onChange={(e) => setForm({ ...form, options: e.target.value })} />
          </Field>
        )}
        <label className="flex items-center gap-2.5 text-[13px] sm:col-span-3">
          <input type="checkbox" className="h-4 w-4 accent-check" checked={form.required} onChange={(e) => setForm({ ...form, required: e.target.checked })} />
          Required for every member
        </label>
      </form>
      <div className="mt-3">
        <ErrorNote error={add.error ?? remove.error} />
      </div>
    </section>
  );
}
