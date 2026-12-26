"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { Empty, Loading, PageHeader } from "@/components/ui";
import { api, call } from "@/lib/api";
import { weekdaysLabel } from "@/lib/groups";
import { useSession } from "@/lib/session";

/** A teacher's home: the groups they mark attendance for. */
export default function TeachPage() {
  const { branches } = useSession();
  const groups = useQuery({ queryKey: ["teach", "groups"], queryFn: () => call(api.GET("/api/v1/teach/groups")) });
  const branchName = new Map(branches.map((b) => [b.id, b.name]));
  const manyBranches = new Set(groups.data?.map((g) => g.branch_id)).size > 1;

  return (
    <>
      <PageHeader title="My groups" meta="Tap a group to mark attendance or see members." />
      {groups.isPending ? (
        <Loading />
      ) : groups.isError ? (
        <Empty title="Couldn't load your groups">{groups.error.message}</Empty>
      ) : groups.data.length === 0 ? (
        <section className="sheet">
          <Empty title="No groups yet">Ask the center to give you your groups.</Empty>
        </section>
      ) : (
        <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {groups.data.map((g) => (
            <li key={g.id}>
              <Link href={`/teach/${g.id}`} className="sheet flex h-full flex-col p-5 transition-colors hover:bg-white">
                <span className="flex items-baseline justify-between gap-3">
                  <span className="display truncate text-[21px] leading-tight">{g.name}</span>
                  <span className="num shrink-0 text-muted">{g.member_count} members</span>
                </span>
                <span className="mt-3 text-[13px] text-muted">
                  {g.attendance_enabled ? weekdaysLabel(g.working_days) : "Attendance off"}
                  {manyBranches && ` · ${branchName.get(g.branch_id) ?? ""}`}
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
