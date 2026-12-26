"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { Empty, Loading, PageHeader } from "@/components/ui";
import { api, call } from "@/lib/api";
import { date, money } from "@/lib/format";
import { useBranchParam } from "@/lib/session";

export default function EventsPage() {
  const branch = useBranchParam();
  const events = useQuery({
    queryKey: ["events", branch],
    queryFn: () => call(api.GET("/api/v1/events", { params: { query: branch } })),
  });

  return (
    <>
      <PageHeader title="Events" meta="One-off payments, separate from regular fees.">
        <Link href="/events/new" className="btn btn-primary">
          New event
        </Link>
      </PageHeader>

      {events.isPending ? (
        <Loading />
      ) : events.isError ? (
        <Empty title="Couldn't load events">{events.error.message}</Empty>
      ) : events.data.length === 0 ? (
        <section className="sheet">
          <Empty title="No events yet">Create an event, then invite members or whole groups to pay for it.</Empty>
        </section>
      ) : (
        <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {events.data.map((e) => {
            const rate = e.invited ? e.paid / e.invited : 0;
            return (
              <li key={e.id}>
                <Link href={`/events/${e.id}`} className="sheet flex h-full flex-col p-5 transition-colors hover:bg-white">
                  <span className="flex items-baseline justify-between gap-3">
                    <span className="display truncate text-[21px] leading-tight">{e.title}</span>
                    <span className="shrink-0 text-muted">{date(e.event_date, { short: true })}</span>
                  </span>
                  <span className="mt-3 text-ink">
                    <span className="num">{money(e.amount_paise, { short: true })}</span> per member
                  </span>
                  {/* one line held for details so every card's numbers sit on the same line */}
                  <span className="mt-1 min-h-[1.25rem] truncate text-[13px] text-muted">{e.description}</span>
                  <span className="mt-auto pt-5">
                    {e.invited ? (
                      <>
                        <span className="flex items-baseline justify-between gap-3 text-[13px]">
                          <span className="num">
                            <span className="font-medium text-ink">{e.paid}</span>
                            <span className="text-muted"> of {e.invited} paid</span>
                          </span>
                          <span className="text-muted">
                            {e.outstanding_paise ? (
                              <>
                                <span className="num font-medium text-ink">{money(e.outstanding_paise, { short: true })}</span> pending
                              </>
                            ) : (
                              "All collected"
                            )}
                          </span>
                        </span>
                        <span className="mt-2 block h-1.5 overflow-hidden rounded-full bg-[#d5e0d6]">
                          <span className="block h-full rounded-full bg-[#2c6a4c]" style={{ width: `${rate * 100}%` }} />
                        </span>
                      </>
                    ) : (
                      <span className="text-[13px] text-muted">No one invited yet</span>
                    )}
                  </span>
                </Link>
              </li>
            );
          })}
        </ul>
      )}

    </>
  );
}
