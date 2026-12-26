"use client";

import { useEffect, useRef, useState } from "react";
import type { Schemas } from "@/lib/api";
import { money } from "@/lib/format";

// One hue, two steps (validated: ordinal, light end 2.1:1 -> legend + tooltip carry it).
const TRACK = "#9db6a3"; // billed
const FILL = "#2c6a4c"; // collected, students
const GRID = "#e1e7df";
const AXIS = "#56635b";
const HOVER_BAND = "#e7ede4";

export type By = "day" | "week" | "month";
type Point = Schemas["TrendPoint"];

const SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const WEEKDAY = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

const parts = (iso: string) => {
  const [y, m, d] = iso.split("-").map(Number);
  return { y, m: m - 1, d, weekday: WEEKDAY[new Date(y, m - 1, d).getDay()] };
};

function axisLabel(iso: string, by: By, first: boolean): string {
  const { m, d } = parts(iso);
  if (by === "month") return SHORT[m];
  if (by === "day" && !first && d !== 1) return String(d);
  return `${d} ${SHORT[m]}`;
}

function title(iso: string, by: By): string {
  const { y, m, d, weekday } = parts(iso);
  if (by === "month") return `${LONG[m]} ${y}`;
  if (by === "week") return `Week of ${d} ${SHORT[m]}`;
  return `${weekday}, ${d} ${SHORT[m]}`;
}

function niceMax(v: number, floor: number): number {
  if (v <= 0) return floor;
  const exp = 10 ** Math.floor(Math.log10(v));
  return [1, 2, 2.5, 5, 10].find((s) => s * exp >= v)! * exp;
}

function compact(paise: number): string {
  const r = paise / 100;
  if (r >= 1e7) return `₹${+(r / 1e7).toFixed(1)}Cr`;
  if (r >= 1e5) return `₹${+(r / 1e5).toFixed(1)}L`;
  if (r >= 1e3) return `₹${+(r / 1e3).toFixed(1)}K`;
  return `₹${r}`;
}

/** Column rounded only at its data end (top), square on the baseline. */
function column(x: number, y: number, w: number, h: number): string {
  if (h <= 0) return "";
  const r = Math.min(4, h, w / 2);
  return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
}

const PAD = { top: 12, right: 8, bottom: 26, left: 52 };

/** Two charts on one time axis: money (billed vs collected) and students who paid. Hover is shared. */
export function TrendCharts({ data, by }: { data: Point[]; by: By }) {
  const wrap = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0); // measured before drawing, so the charts never overflow
  const [hover, setHover] = useState<{ i: number; chart: string } | null>(null);

  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setWidth(e.contentRect.width));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const plotW = Math.max(0, width - PAD.left - PAD.right);
  const slot = data.length ? plotW / data.length : 0;
  const every = Math.max(1, Math.ceil(data.length / Math.max(1, Math.floor(plotW / 48)))); // label spacing
  const x = (i: number) => PAD.left + slot * i;

  const shared = { data, by, width, slot, every, x, hover, setHover };
  return (
    <div ref={wrap} className="min-w-0">
      <div className="mb-4 flex items-center gap-5 text-[13px] text-muted">
        <span className="flex items-center gap-2">
          <span className="h-2.5 w-2.5 rounded-[3px]" style={{ background: TRACK }} /> Billed
        </span>
        <span className="flex items-center gap-2">
          <span className="h-2.5 w-2.5 rounded-[3px]" style={{ background: FILL }} /> Collected
        </span>
      </div>
      <MoneyPlot {...shared} />
      <h2 className="mb-1 mt-9 font-semibold">Students who paid</h2>
      <p className="mb-4 text-[13px] text-muted">Each student counted once per {by}</p>
      <StudentsPlot {...shared} />
    </div>
  );
}

type Shared = {
  data: Point[];
  by: By;
  width: number;
  slot: number;
  every: number;
  x: (i: number) => number;
  hover: { i: number; chart: string } | null; // both charts highlight i; only `chart` shows the tooltip
  setHover: (h: { i: number; chart: string } | null) => void;
};

function Frame({
  height,
  label,
  ticks,
  y,
  tickLabel,
  shared,
  focusable,
  children,
}: {
  height: number;
  label: string;
  ticks: number[];
  y: (v: number) => number;
  tickLabel: (v: number) => string;
  shared: Shared;
  focusable?: boolean;
  children: React.ReactNode;
}) {
  const { data, by, width, slot, every, x, setHover } = shared;
  const hover = shared.hover?.i ?? null;
  const plotH = height - PAD.top - PAD.bottom;
  const active = hover != null && shared.hover?.chart === label ? data[hover] : null;
  const TIP = 180;
  // Beside the hovered slot, on whichever side has room, so it never hides the mark itself.
  const tipLeft =
    hover == null ? 0 : x(hover) + slot + 8 + TIP <= width ? x(hover) + slot + 8 : Math.max(0, x(hover) - 8 - TIP);
  return (
    <div className="relative" style={{ minHeight: height }}>
      {width > 0 && (
        <svg width={width} height={height} role="img" aria-label={label} className="block">
          {hover != null && <rect x={x(hover)} y={PAD.top} width={slot} height={plotH} fill={HOVER_BAND} rx={3} />}
          {ticks.map((t) => (
            <g key={t}>
              <line x1={PAD.left} x2={width - PAD.right} y1={y(t)} y2={y(t)} stroke={GRID} strokeWidth={1} />
              <text x={PAD.left - 10} y={y(t)} dy="0.32em" textAnchor="end" fontSize={11} fill={AXIS} className="num">
                {tickLabel(t)}
              </text>
            </g>
          ))}
          {children}
          {data.map((p, i) => (
            <g key={p.start}>
              {(hover === i || (i % every === 0 && (hover == null || Math.abs(i - hover) >= every))) && (
                <text
                  x={x(i) + slot / 2}
                  y={height - 8}
                  textAnchor="middle"
                  fontSize={11}
                  fill={hover === i ? "#16211b" : AXIS}
                  fontWeight={hover === i ? 600 : 400}
                  className="num"
                >
                  {axisLabel(p.start, by, i === 0)}
                </text>
              )}
              {/* hit target: the whole slot, not just the thin mark */}
              <rect
                x={x(i)}
                y={PAD.top}
                width={slot}
                height={plotH + PAD.bottom}
                fill="transparent"
                onMouseEnter={() => setHover({ i, chart: label })}
                onMouseLeave={() => setHover(null)}
                onFocus={() => setHover({ i, chart: label })}
                onBlur={() => setHover(null)}
                tabIndex={focusable ? 0 : undefined}
                aria-label={
                  focusable
                    ? `${title(p.start, by)}: billed ${money(p.billed_paise)}, collected ${money(p.collected_paise)}, ${p.payers} ${p.payers === 1 ? "student" : "students"} paid`
                    : undefined
                }
              />
            </g>
          ))}
        </svg>
      )}
      {active && hover != null && (
        <div
          className="pointer-events-none absolute top-0 z-10 rounded-lg bg-ink px-3 py-2.5 text-[12px] text-accent-ink"
          style={{ left: tipLeft, width: TIP }}
        >
          <p className="mb-1.5 font-semibold">{title(active.start, by)}</p>
          <Row label="Billed" value={money(active.billed_paise)} />
          <Row label="Collected" value={money(active.collected_paise)} />
          <Row label="Students paid" value={String(active.payers)} />
        </div>
      )}
    </div>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <p className="flex justify-between gap-4">
      <span className="opacity-75">{label}</span>
      <span className="num">{value}</span>
    </p>
  );
}

function MoneyPlot(shared: Shared) {
  const { data, slot, x } = shared;
  const H = 240;
  const plotH = H - PAD.top - PAD.bottom;
  const max = niceMax(Math.max(0, ...data.flatMap((d) => [d.billed_paise, d.collected_paise])), 100000);
  const y = (v: number) => PAD.top + plotH - (v / max) * plotH;
  const barW = Math.max(2, Math.min(24, slot * 0.6));
  return (
    <Frame height={H} label="Billed and collected" ticks={[0, max / 2, max]} y={y} tickLabel={compact} shared={shared} focusable>
      {data.map((d, i) => {
        const left = x(i) + (slot - barW) / 2;
        return (
          <g key={d.start}>
            <path d={column(left, y(d.billed_paise), barW, y(0) - y(d.billed_paise))} fill={TRACK} />
            <path d={column(left, y(d.collected_paise), barW, y(0) - y(d.collected_paise))} fill={FILL} />
          </g>
        );
      })}
    </Frame>
  );
}

function StudentsPlot(shared: Shared) {
  const { data, slot, x } = shared;
  const hover = shared.hover?.i ?? null;
  const H = 160;
  const plotH = H - PAD.top - PAD.bottom;
  const max = Math.max(2, Math.ceil(niceMax(Math.max(0, ...data.map((d) => d.payers)), 2)));
  const y = (v: number) => PAD.top + plotH - (v / max) * plotH;
  const pts = data.map((d, i) => [x(i) + slot / 2, y(d.payers)] as const);
  const line = pts.map(([px, py], i) => `${i ? "L" : "M"}${px},${py}`).join("");
  const area = pts.length > 1 ? `${line}L${pts[pts.length - 1][0]},${y(0)}L${pts[0][0]},${y(0)}Z` : "";
  const showDots = data.length <= 16;
  return (
    <Frame
      height={H}
      label="Students who paid"
      ticks={max % 2 === 0 ? [0, max / 2, max] : [0, max]}
      y={y}
      tickLabel={String}
      shared={shared}
    >
      {area && <path d={area} fill={FILL} fillOpacity={0.08} />}
      {pts.length > 1 && <path d={line} fill="none" stroke={FILL} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />}
      {pts.map(([px, py], i) =>
        showDots || hover === i || pts.length === 1 ? (
          <circle key={data[i].start} cx={px} cy={py} r={4} fill={FILL} stroke="#fbfcfa" strokeWidth={2} />
        ) : null,
      )}
    </Frame>
  );
}
