"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense, useState } from "react";
import { AttendanceTab } from "@/components/attendance";
import { Empty, Loading, PageHeader, Segmented, cx } from "@/components/ui";
import { api, call, type Schemas } from "@/lib/api";
import { phone } from "@/lib/format";
import { weekdaysLabel } from "@/lib/groups";
import { useUrlState } from "@/lib/url-state";

type Tab = "attendance" | "members";

export default function TeachGroupPage() {
  return (
    <Suspense fallback={<Loading />}>
      <TeachGroup />
    </Suspense>
  );
}

function TeachGroup() {
  const { id } = useParams<{ id: string }>();
  const url = useUrlState();
  const group = useQuery({
    queryKey: ["teach", "group", id],
    queryFn: () => call(api.GET("/api/v1/teach/groups/{group_id}", { params: { path: { group_id: id } } })),
  });
  const tab: Tab = url.get("tab") === "members" ? "members" : "attendance";

  if (group.isPending) return <Loading />;
  if (group.isError) return <Empty title="Group not found">{group.error.message}</Empty>;
  const g = group.data;

  return (
    <>
      <PageHeader
        title={g.name}
        meta={
          <>
            <Link href="/teach" className="hover:text-ink">My groups</Link> · {g.member_count} members
            {g.attendance_enabled && ` · ${weekdaysLabel(g.working_days)}`}
            {!g.active && <span className="text-ink"> · Inactive: attendance can&apos;t be marked</span>}
          </>
        }
      />
      <div className="mb-5">
        <Segmented
          label="Group sections"
          value={tab}
          onChange={(v) => url.set({ tab: v === "attendance" ? null : v })}
          options={[
            { value: "attendance", label: "Attendance" },
            { value: "members", label: "Members" },
          ]}
        />
      </div>
      {tab === "attendance" &&
        (g.attendance_enabled ? (
          <AttendanceTab group={g} />
        ) : (
          <section className="sheet">
            <Empty title="Attendance is off for this group">Ask the center to turn it on.</Empty>
          </section>
        ))}
      {tab === "members" && <Members groupId={g.id} />}
    </>
  );
}

function Members({ groupId }: { groupId: string }) {
  const members = useQuery({
    queryKey: ["teach", "members", groupId],
    queryFn: () => call(api.GET("/api/v1/teach/groups/{group_id}/members", { params: { path: { group_id: groupId } } })),
  });
  const [q, setQ] = useState("");
  const text = q.trim().toLowerCase();
  const digits = text.replace(/\D/g, "");
  const match = (m: Schemas["TeachMemberOut"]) =>
    !text || m.name.toLowerCase().includes(text) || (digits.length > 0 && (m.phone.includes(digits) || !!m.guardian_phone?.includes(digits)));
  const rows = (members.data ?? []).filter(match);

  return (
    <section className="sheet p-2">
      {(members.data?.length ?? 0) > 0 && (
        <div className="px-3 pb-3 pt-2">
          <input type="search" className="input w-full sm:w-64" placeholder="Search name or phone" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search members" />
        </div>
      )}
      {members.isPending ? (
        <Loading />
      ) : members.isError ? (
        <Empty title="Couldn't load members">{members.error.message}</Empty>
      ) : !members.data.length ? (
        <Empty title="No members in this group yet" />
      ) : !rows.length ? (
        <Empty title="No one matches" />
      ) : (
        <div className="overflow-x-auto">
          <table className="ledger">
            <thead>
              <tr>
                <th>Member</th>
                <th>Phone</th>
                <th>Guardian</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((m) => (
                <tr key={m.id}>
                  <td className={cx("whitespace-nowrap font-medium", !m.active && "text-faint")}>
                    {m.name}
                    {!m.active && <span className="ml-1.5 text-[12px] font-normal">inactive</span>}
                  </td>
                  <td className="num whitespace-nowrap">
                    <a href={`tel:${m.phone}`} className="hover:text-accent">{phone(m.phone)}</a>
                  </td>
                  <td className="num whitespace-nowrap">
                    {m.guardian_phone ? (
                      <a href={`tel:${m.guardian_phone}`} className="hover:text-accent">{phone(m.guardian_phone)}</a>
                    ) : (
                      <span className="text-faint">–</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
