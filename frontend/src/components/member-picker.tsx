"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { cx, usePopover } from "@/components/ui";
import { api, call, type Schemas } from "@/lib/api";
import { phone } from "@/lib/format";

type Member = Schemas["MemberOut"];
type Sort = "name" | "newest" | "oldest";
const NO_GROUP = "none";

/** Every active member of a branch (paged from the API; the picker filters them in the browser). */
async function allMembers(branchId: string): Promise<Member[]> {
  // shortcut: loads the whole branch; move filtering to the server past a few thousand members.
  const out: Member[] = [];
  for (let page = 1; ; page++) {
    const r = await call(api.GET("/api/v1/members", { params: { query: { branch_id: branchId, page, page_size: 200 } } }));
    out.push(...r.items);
    if (out.length >= r.total || r.items.length === 0) return out;
  }
}

/**
 * Pick members from one list: search, filter by groups (or "not in a group"), sort, and
 * Select all on whatever is shown. `invited` members show as already in and can't be ticked.
 */
export function MemberPicker({
  branchId,
  selected,
  onChange,
  invited = new Set(),
}: {
  branchId: string;
  selected: Set<string>;
  onChange: (next: Set<string>) => void;
  invited?: Set<string>;
}) {
  const members = useQuery({ queryKey: ["members", "all", branchId], queryFn: () => allMembers(branchId) });
  const groups = useQuery({
    queryKey: ["groups", { branch_id: branchId }],
    queryFn: () => call(api.GET("/api/v1/groups", { params: { query: { branch_id: branchId } } })),
  });
  const [q, setQ] = useState("");
  const [groupIds, setGroupIds] = useState<string[]>([]);
  const [sort, setSort] = useState<Sort>("name");

  const text = q.trim().toLowerCase();
  const digits = text.replace(/\D/g, "");
  const shown = (members.data ?? [])
    .filter((m) => !text || m.name.toLowerCase().includes(text) || (digits.length > 0 && m.phone.includes(digits)))
    .filter(
      (m) =>
        !groupIds.length ||
        m.groups.some((g) => groupIds.includes(g.id)) ||
        (groupIds.includes(NO_GROUP) && m.groups.length === 0),
    )
    .sort((a, b) =>
      sort === "name" ? a.name.localeCompare(b.name) : sort === "newest" ? b.created_at.localeCompare(a.created_at) : a.created_at.localeCompare(b.created_at),
    );
  const pickable = shown.filter((m) => !invited.has(m.id)).map((m) => m.id);
  const allPicked = pickable.length > 0 && pickable.every((id) => selected.has(id));
  const set = (ids: string[], on: boolean) => {
    const next = new Set(selected);
    ids.forEach((id) => (on ? next.add(id) : next.delete(id)));
    onChange(next);
  };

  if (members.isPending) return <p className="py-4 text-muted">Loading members…</p>;
  if (members.isError) return <p className="py-4 text-warn">{members.error.message}</p>;
  if (!members.data.length) return <p className="py-4 text-muted">This branch has no members yet.</p>;

  return (
    <div className="rounded-xl border border-rule">
      <div className="flex flex-wrap items-center gap-2 border-b border-rule p-3">
        <input
          type="search"
          className="input w-full sm:w-auto sm:min-w-0 sm:max-w-56 sm:flex-1"
          placeholder="Search name or phone"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          aria-label="Search members"
        />
        <GroupFilter groups={(groups.data ?? []).filter((g) => g.active)} value={groupIds} onChange={setGroupIds} />
        <select className="input w-auto" value={sort} onChange={(e) => setSort(e.target.value as Sort)} aria-label="Sort members">
          <option value="name">Name, A to Z</option>
          <option value="newest">Newest added first</option>
          <option value="oldest">Oldest added first</option>
        </select>
      </div>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 px-3 pt-3 text-[13px]">
        <span className="text-muted">
          <span className="num font-medium text-ink">{selected.size}</span> selected
        </span>
        <button
          type="button"
          className="font-medium text-accent hover:text-accent-deep disabled:text-faint"
          disabled={!pickable.length}
          onClick={() => set(pickable, !allPicked)}
        >
          {allPicked ? "Unselect all" : "Select all"}
          {(text || groupIds.length > 0) && pickable.length > 0 && ` ${pickable.length} shown`}
        </button>
      </div>
      {shown.length ? (
        <ul className="max-h-[420px] overflow-auto p-2">
          {shown.map((m) => {
            const already = invited.has(m.id);
            return (
              <li key={m.id}>
                <label className={cx("flex items-center gap-3 rounded-md px-2 py-2", already ? "cursor-default" : "cursor-pointer hover:bg-band")}>
                  <input
                    type="checkbox"
                    className="h-4 w-4 shrink-0 accent-check"
                    checked={already || selected.has(m.id)}
                    disabled={already}
                    onChange={(e) => set([m.id], e.target.checked)}
                  />
                  <span className="min-w-0 flex-1">
                    <span className={cx("block truncate", already && "text-muted")}>{m.name}</span>
                    <span className="block truncate text-[12px] text-muted">{m.groups.map((g) => g.name).join(", ") || "Not in a group"}</span>
                  </span>
                  {already ? (
                    <span className="shrink-0 text-[13px] text-muted">Invited</span>
                  ) : (
                    <span className="num hidden shrink-0 text-[13px] text-muted sm:inline">{phone(m.phone)}</span>
                  )}
                </label>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="px-4 py-6 text-[13px] text-muted">No one matches.</p>
      )}
    </div>
  );
}

/** Tick any groups (or "Not in a group") to narrow the list. */
function GroupFilter({ groups, value, onChange }: { groups: Schemas["GroupOut"][]; value: string[]; onChange: (ids: string[]) => void }) {
  const { open, setOpen, wrap, trigger } = usePopover();
  const name = (id: string) => (id === NO_GROUP ? "Not in a group" : groups.find((g) => g.id === id)?.name);
  const label = !value.length ? "All groups" : value.length === 1 ? (name(value[0]) ?? "1 group") : `${value.length} groups`;
  const options = [...groups.map((g) => ({ id: g.id, name: g.name })), { id: NO_GROUP, name: "Not in a group" }];
  return (
    <div ref={wrap} className="relative">
      <button
        ref={trigger}
        type="button"
        className="input inline-flex w-auto max-w-[220px] items-center gap-2.5"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={`Filter by group: ${label}`}
        onClick={() => setOpen(!open)}
      >
        <span className="truncate">{label}</span>
        <svg width="10" height="6" viewBox="0 0 10 6" aria-hidden className={cx("shrink-0 text-muted transition-transform", open && "rotate-180")}>
          <path d="M1 1l4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>
      {open && (
        <div
          role="dialog"
          aria-label="Filter by group"
          className="sheet absolute left-0 top-full z-30 mt-2 w-[min(260px,calc(100vw-32px))] border border-rule shadow-[0_3px_8px_-3px_rgba(22,33,27,0.22)]"
        >
          <ul className="max-h-[300px] overflow-auto p-1">
            {options.map((o) => (
              <li key={o.id}>
                <label className="flex cursor-pointer items-center gap-2.5 rounded-md px-2 py-1.5 text-[13px] hover:bg-band">
                  <input
                    type="checkbox"
                    className="h-4 w-4 shrink-0 accent-check"
                    checked={value.includes(o.id)}
                    onChange={() => onChange(value.includes(o.id) ? value.filter((x) => x !== o.id) : [...value, o.id])}
                  />
                  <span className="min-w-0 truncate">{o.name}</span>
                </label>
              </li>
            ))}
          </ul>
          <div className="flex justify-end border-t border-rule p-2">
            <button type="button" className="btn btn-quiet btn-sm" disabled={!value.length} onClick={() => onChange([])}>
              Clear
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
