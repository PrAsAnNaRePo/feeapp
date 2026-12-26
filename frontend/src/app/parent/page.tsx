"use client";

import { useQuery } from "@tanstack/react-query";
import { Suspense } from "react";
import { MonthPicker } from "@/components/attendance";
import { Empty, Loading, Segmented, cx } from "@/components/ui";
import { api, call } from "@/lib/api";
import { date, monthIso, monthLabel } from "@/lib/format";
import { useUrlState } from "@/lib/url-state";

export default function ParentPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Attendance />
    </Suspense>
  );
}

function Attendance() {
  const url = useUrlState();
  const me = useQuery({ queryKey: ["parent", "me"], queryFn: () => call(api.GET("/api/v1/parent/me")) });
  const kids = me.data?.children ?? [];
  const child = kids.find((c) => c.id === url.get("child")) ?? kids[0];
  const month = url.get("month") ?? monthIso();
  const sheet = useQuery({
    queryKey: ["parent", "attendance", child?.id, month],
    queryFn: () =>
      call(api.GET("/api/v1/parent/children/{member_id}/attendance", { params: { path: { member_id: child!.id }, query: { month } } })),
    enabled: !!child,
    placeholderData: (prev, q) => (q?.queryKey[2] === child?.id ? prev : undefined),
  });

  if (!child) return <Loading />;

  return (
    <>
      {kids.length > 1 && (
        <div className="mb-8">
          <Segmented
            label="Child"
            value={child.id}
            onChange={(id) => url.set({ child: id })}
            options={kids.map((c) => ({ value: c.id, label: c.name.split(" ")[0] }))}
          />
        </div>
      )}

      <div className="mb-6 flex flex-wrap items-end justify-between gap-x-6 gap-y-4">
        <div className="min-w-0">
          <h1 className="display text-[32px] leading-tight">{child.name}</h1>
          <p className="mt-1 text-muted">{child.center}</p>
        </div>
        <MonthPicker month={month} onChange={(m) => url.set({ month: m === monthIso() ? null : m })} />
      </div>

      {child.groups.length === 0 ? (
        <Empty title="No attendance yet">{child.center} doesn&apos;t take attendance for {child.name.split(" ")[0]}&apos;s classes.</Empty>
      ) : sheet.isPending ? (
        <Loading />
      ) : sheet.isError ? (
        <Empty title="Couldn't load attendance">{sheet.error.message}</Empty>
      ) : sheet.data.groups.length === 0 ? (
        <Empty title={`No classes in ${monthLabel(month)}`}>
          {child.name.split(" ")[0]} wasn&apos;t in a class that takes attendance this month.
        </Empty>
      ) : (
        <div className="space-y-4">
          {sheet.data.groups.map((g) => (
            <section key={g.id} className="sheet p-5 sm:p-6">
              <div className="mb-4 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                <h2 className="text-[17px] font-semibold">{g.name}</h2>
                {g.present + g.absent > 0 && (
                  <p className="text-muted">
                    <span className="num text-[22px] font-semibold text-ink">
                      {g.present} of {g.present + g.absent}
                    </span>{" "}
                    classes attended
                  </p>
                )}
              </div>
              {g.days.length === 0 ? (
                <p className="text-muted">No classes marked in {monthLabel(month)} yet.</p>
              ) : (
                <ul className="flex flex-wrap gap-1.5">
                  {g.days.map((d) => (
                    <li
                      key={d.date}
                      title={`${date(d.date)}: ${d.status}`}
                      aria-label={`${date(d.date)}: ${d.status}`}
                      className="w-12 rounded-md bg-paper py-1.5 text-center leading-tight"
                    >
                      <span className={cx("num block font-medium", d.status === "cancelled" && "text-faint line-through")}>
                        {Number(d.date.slice(8))}
                      </span>
                      <span className="block text-[10px] text-muted">
                        {new Date(`${d.date}T00:00:00`).toLocaleDateString("en-IN", { weekday: "short" })}
                      </span>
                      <span
                        className={cx(
                          "mt-1 block text-[13px]",
                          d.status === "present" ? "font-semibold text-accent" : d.status === "absent" ? "text-warn" : "text-faint",
                        )}
                      >
                        {d.status === "present" ? "P" : d.status === "absent" ? "A" : "–"}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          ))}
          <p className="px-1 text-[12px] text-muted">
            <span className="font-semibold text-accent">P</span> present, <span className="text-warn">A</span> absent, and a
            crossed-out date means the class was cancelled.
          </p>
        </div>
      )}
    </>
  );
}
