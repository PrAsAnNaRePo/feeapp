"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { Empty, Loading, PageHeader } from "@/components/ui";
import { api, call } from "@/lib/api";
import { feeSummary, weekdaysLabel } from "@/lib/groups";
import { useBranchParam } from "@/lib/session";

export default function GroupsPage() {
  const branch = useBranchParam();
  const groups = useQuery({
    queryKey: ["groups", branch],
    queryFn: () => call(api.GET("/api/v1/groups", { params: { query: branch } })),
  });

  return (
    <>
      <PageHeader title="Groups" meta="Each group has its own fee, members and schedule.">
        <Link href="/groups/new" className="btn btn-primary">
          New group
        </Link>
      </PageHeader>

      {groups.isPending ? (
        <Loading />
      ) : groups.isError ? (
        <Empty title="Couldn't load groups">{groups.error.message}</Empty>
      ) : groups.data.length === 0 ? (
        <section className="sheet">
          <Empty title="No groups yet">Create a group, set its fee, then add members. Fees are billed automatically.</Empty>
        </section>
      ) : (
        <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {groups.data.map((g) => (
            <li key={g.id}>
              <Link href={`/groups/${g.id}`} className="sheet flex h-full flex-col p-5 transition-colors hover:bg-white">
                <span className="flex items-baseline justify-between gap-3">
                  <span className="display truncate text-[21px] leading-tight">{g.name}</span>
                  <span className="num shrink-0 text-muted">{g.member_count} members</span>
                </span>
                <span className="mt-3 text-ink">{feeSummary(g)}</span>
                <span className="mt-1 text-[13px] text-muted">
                  {g.attendance_enabled ? weekdaysLabel(g.working_days) : "No attendance"}
                  {!g.active && <span className="font-medium text-ink"> · Inactive</span>}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
