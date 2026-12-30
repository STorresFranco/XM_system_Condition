"use client";

import { useState, type ReactNode } from "react";
import { Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { isPartial, type Bucket } from "@/lib/analytics";
import { formatDay, formatMonth, formatShortDay } from "@/lib/dates";
import { formatNumber, formatTick } from "@/lib/format";
import type { Resolution } from "@/lib/types";

export type Series = {
  /** Row key of the value. */
  key: string;
  label: string;
  color: string;
  dashed?: boolean;
  /** "stack" piles areas up; "band" fills between the two keys of `bounds`. */
  shape?: "line" | "stack" | "band";
  bounds?: [string, string];
};

type Props = {
  title: string;
  buckets: Bucket[];
  resolution: Resolution;
  series: Series[];
  unit: string;
  axisLabel: string;
  action?: ReactNode;
  /** Value of a thin guide line, e.g. 100 % of the historical mean. */
  guide?: number;
  /** Fixed vertical axis; without it the axis follows the data. */
  axis?: { domain: [number, number]; ticks: number[] };
  /** Draw days with provisional demand apart from the final ones. */
  showProvisional?: boolean;
};

type Point = { bucket: Bucket } & Record<string, unknown>;

const PROVISIONAL = "provisional";
/** "river:BATA" and "riverPct:BATA" are the same line, so it stays hidden when the unit changes. */
const lineId = (key: string) => key.split(":")[1] ?? key;
const value = (bucket: Bucket | undefined, key: string) => bucket?.values[key] ?? null;

function bandOf(bucket: Bucket, [low, high]: [string, string]): [number, number] | null {
  const [min, max] = [value(bucket, low), value(bucket, high)];
  return min !== null && max !== null && min <= max ? [min, max] : null;
}

/** Areas are drawn as explicit [from, to] ranges, so a missing day stays a gap instead of falling to zero. */
function toPoints(buckets: Bucket[], series: Series[], splitProvisional: boolean): Point[] {
  return buckets.map((bucket, index) => {
    const point: Point = { bucket, date: bucket.date };
    let base = 0;
    for (const item of series) {
      const current = value(bucket, item.key);
      if (item.shape === "band") {
        point[item.key] = item.bounds ? bandOf(bucket, item.bounds) : null;
      } else if (item.shape === "stack") {
        point[item.key] = current === null ? null : [base, base + current];
        base += current ?? 0;
      } else {
        point[item.key] = current;
        if (splitProvisional) {
          const next = buckets[index + 1];
          if (bucket.provisionalDays > 0) point[item.key] = null;
          // The day before joins both strokes.
          if (bucket.provisionalDays > 0 || (next && next.provisionalDays > 0)) point[PROVISIONAL] = current;
        }
      }
    }
    return point;
  });
}

function ChartTooltip({ active, payload, series, unit, resolution }: {
  active?: boolean; payload?: readonly { payload?: Point }[]; series: Series[]; unit: string; resolution: Resolution;
}) {
  const bucket = payload?.[0]?.payload?.bucket;
  if (!active || !bucket) return null;
  const rows = series.flatMap((item) => {
    if (item.shape === "band") {
      const band = item.bounds && bandOf(bucket, item.bounds);
      return band ? [{ ...item, label: "Mínimo", text: formatNumber(band[0]) }, { ...item, label: "Máximo", text: formatNumber(band[1]) }] : [];
    }
    const current = value(bucket, item.key);
    return current === null ? [] : [{ ...item, text: formatNumber(current) }];
  });
  if (rows.length === 0) return null;
  const stacked = series.filter((item) => item.shape === "stack");
  const total = stacked.reduce((sum, item) => sum + (value(bucket, item.key) ?? 0), 0);
  // Stacked series read top to bottom, like the chart.
  const ordered = stacked.length > 0 ? rows.toReversed() : rows;
  const coverage = bucket.coverage?.[series[0]!.key];
  return (
    <div className="tooltip">
      <p className="tooltip-title">{resolution === "monthly" ? formatMonth(bucket.date) : formatDay(bucket.date)}</p>
      <ul>
        {ordered.map((row) => (
          <li key={row.label}>
            <i style={{ background: row.color }} /><span>{row.label}</span><b>{row.text} {unit}</b>
          </li>
        ))}
        {stacked.length > 1 && <li className="tooltip-total"><i /><span>Total</span><b>{formatNumber(total)} {unit}</b></li>}
      </ul>
      {coverage && coverage.days < coverage.of && (
        <p>Mes parcial: {coverage.days} de {coverage.of} días, hasta el {formatDay(coverage.asOf)}</p>
      )}
      {series.some((item) => item.key === "demand") && bucket.provisionalDays > 0 && (
        <p>{resolution === "daily" ? "Dato provisional: XM aún lo está corrigiendo" : `Incluye ${bucket.provisionalDays} ${bucket.provisionalDays === 1 ? "día provisional" : "días provisionales"}`}</p>
      )}
    </div>
  );
}

export function SeriesChart({ title, buckets, resolution, series, unit, axisLabel, action, guide, axis, showProvisional = false }: Props) {
  const [hidden, setHidden] = useState<ReadonlySet<string>>(new Set());
  const visible = series.filter((item) => !hidden.has(lineId(item.key)));
  const splitProvisional = showProvisional && resolution === "daily" && buckets.some((bucket) => bucket.provisionalDays > 0);
  const points = toPoints(buckets, visible, splitProvisional);
  const hasData = buckets.some((bucket) => series.some((item) => value(bucket, item.key) !== null));
  const partial = new Set(buckets.filter((bucket) => series.some((item) => isPartial(bucket, item.key))).map((bucket) => bucket.date));
  const isStacked = series.some((item) => item.shape === "stack");
  // A line needs two points; with few of them, show each one.
  const dots = buckets.length <= 12;

  function toggle(id: string) {
    setHidden((current) => {
      const next = new Set(current);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  }

  const formatDate = (date: string) =>
    resolution === "monthly" ? `${formatMonth(date)}${partial.has(date) ? "*" : ""}` : formatShortDay(date);

  return (
    <section className="card chart-card">
      <div className="card-head"><h2>{title}</h2>{action}</div>
      <div className="chart-body">
        {!hasData ? <p className="empty">No hay datos para el período seleccionado</p>
          : visible.length === 0 ? <p className="empty">Todas las series están ocultas. Selecciona una en la leyenda.</p> : (
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={points} margin={{ top: 8, right: 16, bottom: 0, left: 8 }} accessibilityLayer title={title}>
                <CartesianGrid stroke="var(--grid-line)" strokeOpacity={0.65} />
                <XAxis dataKey="date" tickFormatter={formatDate} stroke="var(--axis-line)" tick={{ fill: "var(--text-secondary)", fontSize: 11 }}
                  tickLine={false} minTickGap={18} interval="equidistantPreserveStart" height={22} padding={{ left: dots ? 14 : 0, right: dots ? 14 : 0 }} />
                <YAxis tickFormatter={formatTick} stroke="var(--axis-line)" tick={{ fill: "var(--text-secondary)", fontSize: 11 }} tickLine={false}
                  width={62} domain={axis?.domain ?? (isStacked ? [0, "auto"] : ["auto", "auto"])} ticks={axis?.ticks} interval={axis ? 0 : undefined}
                  label={{ value: axisLabel, angle: -90, position: "insideLeft", fill: "var(--text-secondary)", fontSize: 11, style: { textAnchor: "middle" } }} />
                {guide !== undefined && <ReferenceLine y={guide} ifOverflow="extendDomain" stroke="var(--historical)" strokeOpacity={0.6} strokeDasharray="2 4" />}
                <Tooltip content={<ChartTooltip series={visible} unit={unit} resolution={resolution} />} isAnimationActive={false}
                  cursor={{ stroke: "var(--text-muted)", strokeWidth: 1 }} wrapperStyle={{ zIndex: 5 }} />
                {visible.map((item) => item.shape === "stack" || item.shape === "band" ? (
                  <Area key={item.key} dataKey={item.key} type="linear" fill={item.color} fillOpacity={item.shape === "band" ? 0.25 : 0.85}
                    stroke={item.shape === "band" ? "none" : "var(--surface)"} strokeWidth={1} connectNulls={false} isAnimationActive={false}
                    dot={false} activeDot={false} />
                ) : (
                  <Line key={item.key} dataKey={item.key} type="linear" stroke={item.color} strokeWidth={item.dashed ? 2 : 2.5}
                    strokeDasharray={item.dashed ? "6 5" : undefined} connectNulls={false} isAnimationActive={false}
                    dot={dots ? { r: 3, fill: item.color, strokeWidth: 0 } : false} activeDot={{ r: 4, stroke: "var(--surface)", strokeWidth: 2 }} />
                ))}
                {splitProvisional && visible.length > 0 && (
                  <Line dataKey={PROVISIONAL} type="linear" stroke={visible[0]!.color} strokeOpacity={0.6} strokeWidth={2} strokeDasharray="3 4"
                    connectNulls={false} isAnimationActive={false} dot={false} activeDot={{ r: 4, stroke: "var(--surface)", strokeWidth: 2 }} />
                )}
              </ComposedChart>
            </ResponsiveContainer>
          )}
      </div>
      <div className="legend">
        {series.map((item) => (
          <button key={item.key} type="button" aria-pressed={!hidden.has(lineId(item.key))} title="Mostrar u ocultar" onClick={() => toggle(lineId(item.key))}>
            <i className={item.shape === "stack" || item.shape === "band" ? "swatch" : item.dashed ? "stroke dashed" : "stroke"}
              style={{ color: item.color, opacity: item.shape === "band" ? 0.45 : undefined }} />
            {item.label}
          </button>
        ))}
        {splitProvisional && <span><i className="stroke dashed" style={{ color: series[0]!.color }} />Provisional</span>}
        {resolution === "monthly" && partial.size > 0 && <span>* Mes parcial</span>}
      </div>
    </section>
  );
}
