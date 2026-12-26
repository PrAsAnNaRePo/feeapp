"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense, useState } from "react";
import { DueDrawer } from "@/components/due-drawer";
import { MemberPicker } from "@/components/member-picker";
import { SendReminders } from "@/components/transactions-view";
import { Dialog, DueStatus, Empty, ErrorNote, Loading, Money, PageHeader, Segmented, notify, useAction } from "@/components/ui";
import { api, call, type Schemas } from "@/lib/api";
import { date, phone } from "@/lib/format";
import { useUrlState } from "@/lib/url-state";

type Event = Schemas["EventOut"];
type Due = Schemas["DueOut"];
type Show = "all" | "unpaid" | "paid";

const INVITE_LIST_MAX = 200; // shortcut: one page of invitees; page it if an event ever has more

export default function EventPage() {
  return (
    <Suspense fallback={<Loading />}>
      <EventView />
    </Suspense>
  );
}

function EventView() {
  const { id } = useParams<{ id: string }>();
  const url = useUrlState();
  const event = useQuery({
    queryKey: ["events", id],
    queryFn: () => call(api.GET("/api/v1/events/{event_id}", { params: { path: { event_id: id } } })),
  });
  const dues = useQuery({
    queryKey: ["dues", "event", id],
    queryFn: () => call(api.GET("/api/v1/dues", { params: { query: { event_id: [id], page_size: INVITE_LIST_MAX } } })),
  });
  const [q, setQ] = useState("");
  const [show, setShow] = useState<Show>("all");
  const [reminding, setReminding] = useState(false);

  if (event.isPending) return <Loading />;
  if (event.isError) return <Empty title="Event not found">{event.error.message}</Empty>;
  const e = event.data;
  const invitedRows = (dues.data?.items ?? []).filter((d) => d.status !== "cancelled"); // removed people drop off
  const text = q.trim().toLowerCase();
  const digits = text.replace(/\D/g, "");
  const rows = invitedRows
    .filter((d) => !text || d.payer.name.toLowerCase().includes(text) || (digits.length > 0 && d.payer.phone.includes(digits)))
    .filter((d) => show === "all" || (show === "paid") === (d.status === "paid"))
    .sort((a, b) => a.payer.name.localeCompare(b.payer.name));
  const inviting = url.get("invite") === "1";

  return (
    <>
      <PageHeader
        title={e.title}
        meta={
          <>
            <Link href="/events" className="hover:text-ink">Events</Link> · {date(e.event_date)} · <Money paise={e.amount_paise} /> per member
          </>
        }
      >
        <button className="btn btn-quiet" onClick={() => setReminding(true)}>
          Send reminders
        </button>
        <button className="btn btn-primary" onClick={() => url.set({ invite: "1" })}>
          Invite members
        </button>
      </PageHeader>
      {e.description && <p className="-mt-4 mb-6 max-w-[640px] text-muted">{e.description}</p>}

      <dl className="sheet mb-6 grid grid-cols-2 gap-x-8 gap-y-5 p-6 sm:grid-cols-4">
        <Fact label="Invited">{e.invited}</Fact>
        <Fact label="Paid">
          {e.paid} of {e.invited}
        </Fact>
        <Fact label="Collected">
          <Money paise={e.collected_paise} />
        </Fact>
        <Fact label="Pending">
          <Money paise={e.outstanding_paise} />
        </Fact>
      </dl>

      <section className="sheet p-2">
        {invitedRows.length > 0 && (
          <div className="flex flex-wrap items-center gap-2 px-3 pb-3 pt-2">
            <input type="search" className="input w-full sm:w-64" placeholder="Search name or phone" value={q} onChange={(ev) => setQ(ev.target.value)} aria-label="Search invited members" />
            <Segmented
              label="Show"
              value={show}
              onChange={setShow}
              options={[
                { value: "all", label: "All" },
                { value: "unpaid", label: "Unpaid" },
                { value: "paid", label: "Paid" },
              ]}
            />
          </div>
        )}
        {dues.isPending ? (
          <Loading />
        ) : !invitedRows.length ? (
          <Empty title="No one invited yet">
            <button className="font-medium text-accent hover:text-accent-deep" onClick={() => url.set({ invite: "1" })}>
              Invite members
            </button>
          </Empty>
        ) : !rows.length ? (
          <Empty title="No one matches" />
        ) : (
          <div className="overflow-x-auto">
            <table className="ledger">
              <thead>
                <tr>
                  <th>Member</th>
                  <th className="r">Amount</th>
                  <th className="r">Balance</th>
                  <th>Status</th>
                  <th className="r"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {rows.map((d) => (
                  <InviteeRow key={d.id} due={d} onOpen={() => url.set({ due: d.id })} />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <DueDrawer dueId={url.get("due")} onClose={() => url.set({ due: null })} />
      {reminding && <SendReminders scope={{ event_id: [e.id] }} onClose={() => setReminding(false)} />}
      {inviting && (
        <InviteMore event={e} invited={new Set(invitedRows.map((d) => d.member_id).filter((m): m is string => !!m))} onClose={() => url.set({ invite: null })} />
      )}
    </>
  );
}

/** One invited member. The row opens their fee (record a payment); Remove sits on the right. */
function InviteeRow({ due: d, onOpen }: { due: Due; onOpen: () => void }) {
  const qc = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  // A row has no room for an error line, so a failure is a toast.
  const remove = async () => {
    setBusy(true);
    try {
      await call(api.POST("/api/v1/dues/{due_id}/cancel", { params: { path: { due_id: d.id } } }));
      ["dues", "events", "dashboard"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
      notify(`${d.payer.name} removed from the event`);
    } catch (e) {
      notify(e instanceof Error ? e.message : "Couldn't do that");
    } finally {
      setBusy(false);
      setConfirming(false);
    }
  };
  return (
    <tr data-href tabIndex={0} onClick={onOpen} onKeyDown={(e) => e.key === "Enter" && onOpen()}>
      <td>
        <span className="block whitespace-nowrap font-medium">{d.payer.name}</span>
        <span className="block text-[13px] text-muted">{phone(d.payer.phone)}</span>
      </td>
      <td className="r"><Money paise={d.amount_paise} /></td>
      <td className="r">{d.outstanding_paise ? <Money paise={d.outstanding_paise} className="font-medium" /> : <span className="text-faint">₹0</span>}</td>
      <td className="whitespace-nowrap"><DueStatus status={d.status} overdue={d.is_overdue} /></td>
      <td className="r whitespace-nowrap" onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>
        {confirming ? (
          <span className="inline-flex items-center gap-1">
            <span className="mr-1 text-[13px] text-muted">Remove?</span>
            <button className="btn btn-danger btn-sm" disabled={busy} onClick={remove}>
              Remove
            </button>
            <button className="btn btn-quiet btn-sm" onClick={() => setConfirming(false)}>
              Keep
            </button>
          </span>
        ) : (
          // Only before anything is paid: a part-paid fee can't be cancelled.
          d.status === "pending" &&
          d.paid_paise === 0 && (
            <button className="btn btn-quiet btn-sm text-muted" onClick={() => setConfirming(true)}>
              Remove
            </button>
          )
        )}
      </td>
    </tr>
  );
}

function InviteMore({ event, invited, onClose }: { event: Event; invited: Set<string>; onClose: () => void }) {
  const qc = useQueryClient();
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [sendLinks, setSendLinks] = useState(true);
  const invite = useAction(async () => {
    const r = await call(
      api.POST("/api/v1/events/{event_id}/invite", { params: { path: { event_id: event.id } }, body: { member_ids: [...picked], send_links: sendLinks } }),
    );
    ["events", "dues", "dashboard"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
    notify(`${r.invited} invited`);
    onClose();
  });
  return (
    <Dialog open onClose={onClose} title={`Invite to ${event.title}`}>
      <div className="space-y-4">
        <p className="text-muted">
          Each person you pick gets a fee of <Money paise={event.amount_paise} className="text-ink" />.
        </p>
        <MemberPicker branchId={event.branch_id} selected={picked} onChange={setPicked} invited={invited} />
        <label className="flex items-center gap-2.5 text-[13px]">
          <input type="checkbox" className="h-4 w-4 accent-check" checked={sendLinks} onChange={(e) => setSendLinks(e.target.checked)} />
          Send payment links now
        </label>
        <ErrorNote error={invite.error} />
        <button className="btn btn-primary" disabled={!picked.size || invite.busy} onClick={() => invite.run()}>
          {invite.busy ? "Inviting…" : picked.size ? `Invite ${picked.size}` : "Invite"}
        </button>
      </div>
    </Dialog>
  );
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-[12px] text-muted">{label}</dt>
      <dd className="num mt-1 text-[18px] font-semibold text-ink">{children}</dd>
    </div>
  );
}
