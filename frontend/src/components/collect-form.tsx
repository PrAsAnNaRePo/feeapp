"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { AmountInput, ErrorNote, Field, Money, PageHeader, Segmented, notify, useAction } from "@/components/ui";
import { api, call, type Schemas } from "@/lib/api";
import { phone, toPaise } from "@/lib/format";
import { useSession } from "@/lib/session";

/**
 * Instant collect: a one-off payment link. On a group's page (`group`) it is that group's
 * version: the group's branch, only its active members, and the fee counts under the group.
 */
export function CollectForm({ group }: { group?: Schemas["GroupOut"] }) {
  const qc = useQueryClient();
  const { workingBranch, branches } = useSession();
  const [branchId, setBranchId] = useState(group?.branch_id ?? workingBranch.id);
  const [who, setWho] = useState<"member" | "new">("member");
  const [q, setQ] = useState("");
  const [member, setMember] = useState<{ id: string; name: string; phone: string; guardian_phone?: string | null } | null>(null);
  const [payer, setPayer] = useState({ name: "", phone: "" });
  const [amount, setAmount] = useState("");
  const [title, setTitle] = useState("");
  const [notes, setNotes] = useState("");
  const [sent, setSent] = useState<Schemas["DueDetail"] | null>(null);

  const matches = useQuery({
    queryKey: ["members", "collect", branchId, q],
    queryFn: () => call(api.GET("/api/v1/members", { params: { query: { branch_id: branchId, q, page_size: 6 } } })),
    enabled: !group && who === "member" && q.trim().length >= 2 && !member,
  });
  // In a group: pick from its active members (all loaded), searched right here.
  const groupMembers = useQuery({
    queryKey: ["group-members", group?.id],
    queryFn: () => call(api.GET("/api/v1/groups/{group_id}/members", { params: { path: { group_id: group!.id } } })),
    enabled: !!group,
  });
  const text = q.trim().toLowerCase();
  const digits = text.replace(/\D/g, "");
  const inGroup = (groupMembers.data ?? [])
    .filter((e) => e.active && (!text || e.member.name.toLowerCase().includes(text) || (digits.length > 0 && e.member.phone.includes(digits))))
    .slice(0, 6)
    .map((e) => ({ id: e.member.id, name: e.member.name, phone: e.member.phone, guardian_phone: null }));
  const options = group ? (who === "member" && !member ? { items: inGroup } : undefined) : matches.data;

  const send = useAction(async () => {
    const amount_paise = toPaise(amount);
    if (!amount_paise) throw new Error("Enter a valid amount");
    if (who === "member" && !member) throw new Error("Pick a member");
    const due = await call(
      api.POST("/api/v1/instant-collect", {
        body: {
          branch_id: branchId,
          group_id: group?.id ?? null,
          amount_paise,
          title: title.trim() || "Fee payment",
          notes: notes.trim() || null,
          ...(who === "member" ? { member_id: member!.id } : { payer_name: payer.name, payer_phone: payer.phone }),
        },
      }),
    );
    ["dues", "dashboard"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
    setSent(due);
    notify("Payment link sent on WhatsApp");
  });

  const reset = () => {
    setSent(null);
    setMember(null);
    setQ("");
    setPayer({ name: "", phone: "" });
    setAmount("");
    setTitle("");
    setNotes("");
  };

  if (sent) {
    return (
      <div className="max-w-[560px]">
        {group ? <h2 className="mb-3 font-semibold">Link sent</h2> : <PageHeader title="Link sent" />}
        <div className="sheet space-y-5 p-7">
          <p>
            <span className="font-medium">{sent.payer.name}</span> will get a WhatsApp message to pay{" "}
            <Money paise={sent.amount_paise} className="font-medium" /> for {sent.title.toLowerCase()}.
          </p>
          {sent.pay_url && (
            <div className="flex items-center gap-2 rounded-lg bg-paper p-3">
              <code className="min-w-0 flex-1 truncate text-[13px] text-muted">{sent.pay_url}</code>
              <button className="btn btn-quiet btn-sm" onClick={() => navigator.clipboard.writeText(sent.pay_url!).then(() => notify("Link copied"))}>
                Copy
              </button>
            </div>
          )}
          <button className="btn btn-primary" onClick={reset}>
            Collect another
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-[560px]">
      {group ? (
        <p className="mb-4 text-muted">Send a one-off payment link to a member of {group.name}, or anyone else. It counts under this group.</p>
      ) : (
        <PageHeader title="Instant collect" meta="Send a one-off payment link to anyone." />
      )}
      <form
        className="sheet space-y-6 p-7"
        onSubmit={(e) => {
          e.preventDefault();
          send.run();
        }}
      >
        {!group && branches.length > 1 && (
          <Field label="Branch">
            <select
              className="input"
              value={branchId}
              onChange={(e) => {
                setBranchId(e.target.value);
                setMember(null);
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

        <div className="space-y-3">
          <Segmented
            label="Who pays"
            value={who}
            onChange={setWho}
            options={[
              { value: "member", label: "A member" },
              { value: "new", label: "Someone new" },
            ]}
          />
          {who === "member" ? (
            member ? (
              <div className="flex items-center justify-between rounded-lg bg-paper px-3 py-2.5">
                <span>
                  <span className="font-medium">{member.name}</span>
                  <span className="text-muted"> · {phone(member.guardian_phone ?? member.phone)}</span>
                </span>
                <button type="button" className="btn btn-quiet btn-sm" onClick={() => setMember(null)}>
                  Change
                </button>
              </div>
            ) : (
              <div className="relative">
                <input
                  type="search"
                  className="input"
                  placeholder="Search by name or phone"
                  value={q}
                  onChange={(e) => setQ(e.target.value)}
                  aria-label="Find member"
                  autoFocus
                />
                {options && (
                  <ul className="mt-1 rounded-lg bg-paper p-1">
                    {options.items.map((m) => (
                      <li key={m.id}>
                        <button
                          type="button"
                          onClick={() => setMember(m)}
                          className="flex w-full justify-between rounded-md px-3 py-2 text-left hover:bg-band"
                        >
                          <span className="font-medium">{m.name}</span>
                          <span className="num text-muted">{phone(m.phone)}</span>
                        </button>
                      </li>
                    ))}
                    {options.items.length === 0 && <li className="px-3 py-2 text-muted">No match. Try “Someone new”.</li>}
                  </ul>
                )}
              </div>
            )
          ) : (
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Name">
                <input className="input" required value={payer.name} onChange={(e) => setPayer({ ...payer, name: e.target.value })} />
              </Field>
              <Field label="WhatsApp number">
                <input className="input num" required inputMode="tel" value={payer.phone} onChange={(e) => setPayer({ ...payer, phone: e.target.value })} placeholder="10-digit mobile number" />
              </Field>
            </div>
          )}
        </div>

        <div className="grid gap-4 sm:grid-cols-[180px_1fr]">
          <Field label="Amount">
            <AmountInput value={amount} onChange={setAmount} required placeholder="0.00" />
          </Field>
          <Field label="For">
            <input className="input" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Fee payment" maxLength={200} />
          </Field>
        </div>
        <Field label="Note (optional)">
          <textarea className="input" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={500} />
        </Field>

        <ErrorNote error={send.error} />
        <button className="btn btn-primary" disabled={send.busy}>
          {send.busy ? "Sending…" : "Send payment link"}
        </button>
      </form>
    </div>
  );
}
