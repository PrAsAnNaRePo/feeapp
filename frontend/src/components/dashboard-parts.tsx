"use client";

import { useQuery } from "@tanstack/react-query";
import { type Period, parsePeriod, periodDates } from "@/components/month-range";
import { type By, TrendCharts } from "@/components/trend-charts";
import { Segmented } from "@/components/ui";
import { api, call, type Schemas } from "@/lib/api";
import { money } from "@/lib/format";
import { useUrlState } from "@/lib/url-state";

const ALL_TIME_FROM = "2000-01-01"; // earlier than anything a center can have billed
const BY_LABEL: Record<By, string> = { day: "Days", week: "Weeks", month: "Months" };

/** The dashboard for the period in the URL (?period, ?by): the whole branch, or one group. */
export function useDashboard(scope: { branch_id?: string; group_id?: string }) {
  const url = useUrlState();
  const period: Period = parsePeriod(url.get("period"));
  const allTime = period === "all";
  const single = !allTime && period.from === period.to;
  const query = allTime ? { range_from: ALL_TIME_FROM } : periodDates(period);
  // Chart detail follows the period length; only views that stay readable are offered.
  const days = allTime
    ? Infinity
    : (Date.parse(query.range_to ?? new Date().toLocaleDateString("en-CA")) - Date.parse(query.range_from)) / 864e5 + 1;
  const views = (["day", "week", "month"] as const).filter((v) => (v === "day" ? days <= 92 : v === "week" ? days <= 731 : true));
  const auto: By = days <= 31 ? "day" : days <= 184 ? "week" : "month";
  const by = views.find((v) => v === url.get("by")) ?? auto;
  const dash = useQuery({
    queryKey: ["dashboard", scope, query, by],
    queryFn: () => call(api.GET("/api/v1/dashboard", { params: { query: { ...scope, ...query, by } } })),
    placeholderData: (prev) => prev,
  });
  const setBy = (v: By) => url.set({ by: v === auto ? null : v });
  return { url, period, allTime, single, query, views, by, setBy, dash };
}

/** "in November" for a single month, else nothing (the period is in the header). */
export function withinLabel(d: Schemas["DashboardOut"], single: boolean): string {
  if (!single) return "";
  const end = new Date(`${d.range_to}T00:00:00`);
  const name = new Intl.DateTimeFormat("en-IN", {
    month: "long",
    year: end.getFullYear() === new Date().getFullYear() ? undefined : "numeric",
  }).format(end);
  return ` in ${name}`;
}

export function Totals({ d, within }: { d: Schemas["DashboardOut"]; within: string }) {
  return (
    <section className="sheet grid grid-cols-2 gap-x-6 gap-y-7 p-7 md:grid-cols-[1.4fr_1fr_1fr] md:items-end">
      <div className="col-span-2 md:col-span-1">
        <p className="label">Collected{within}</p>
        <p className="mt-2 text-[44px] font-semibold leading-none tracking-[-0.01em] text-ink">{money(d.totals.collected_paise, { short: true })}</p>
      </div>
      <Figure label={`Billed${within}`} paise={d.totals.billed_paise} />
      <Figure label="Yet to collect" paise={d.totals.outstanding_paise} />
    </section>
  );
}

export function TrendSection({
  d,
  views,
  by,
  onBy,
}: {
  d: Schemas["DashboardOut"];
  views: readonly By[];
  by: By;
  onBy: (v: By) => void;
}) {
  return (
    <section className="sheet min-w-0 p-6">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-semibold">Billed and collected</h2>
        {views.length > 1 && (
          <Segmented label="Chart detail" value={by} onChange={onBy} options={views.map((v) => ({ value: v, label: BY_LABEL[v] }))} />
        )}
      </div>
      <TrendCharts data={d.trend} by={d.by} />
    </section>
  );
}

function Figure({ label, paise }: { label: string; paise: number }) {
  return (
    <div>
      <p className="label">{label}</p>
      <p className="mt-2 text-[22px] font-semibold leading-none text-ink">{money(paise, { short: true })}</p>
    </div>
  );
}
