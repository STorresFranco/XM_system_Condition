"use client";

import { Coins, Droplet, Droplets, Flame, Plug, Waves } from "lucide-react";
import { kpi, sevenDayAverage } from "@/lib/analytics";
import { formatShortDay } from "@/lib/dates";
import { formatNumber } from "@/lib/format";
import { COLORS, TECHNOLOGIES } from "@/lib/mappings";
import { BoardFrame, type BoardData } from "./BoardFrame";
import { MetricCard } from "./MetricCard";
import { SeriesChart } from "./SeriesChart";
import { SummaryTable } from "./SummaryTable";
import { SystemInflowChart } from "./SystemInflowChart";

const METRICS = [
  { key: "demand", label: "Demanda", icon: Plug, color: COLORS.demand, unit: "GWh/día", kind: "relative", changeUnit: "%" },
  { key: "inflowPct", label: "Aportes", icon: Droplets, color: COLORS.inflow, unit: "%", unitNote: "de media histórica", kind: "absolute", changeUnit: "p.p." },
  { key: "volTotal", label: "Volumen útil", icon: Waves, color: COLORS.reservoir, unit: "%", kind: "absolute", changeUnit: "p.p." },
  { key: "priceAvg", label: "Precio de bolsa", icon: Coins, color: COLORS.spot, unit: "COP/kWh", kind: "absolute", changeUnit: "COP/kWh" },
  { key: "gen:hydro", label: "Gx hidráulica", icon: Droplet, color: COLORS.hydro, unit: "GWh/día", kind: "relative", changeUnit: "%" },
  { key: "gen:thermal", label: "Gx térmica", icon: Flame, color: COLORS.thermal, unit: "GWh/día", kind: "relative", changeUnit: "%" },
] as const;

const SUMMARY = [
  { key: "demand", label: "Demanda (GWh/día)" },
  { key: "inflowPct", label: "Aportes (% media histórica)", percent: true },
  { key: "volTotal", label: "Volumen útil (%)", percent: true },
  { key: "priceAvg", label: "Precio promedio (COP/kWh)" },
  { key: "priceMin", label: "Precio mínimo (COP/kWh)" },
  { key: "priceMax", label: "Precio máximo (COP/kWh)" },
  { key: "gen:hydro", label: "Generación hidráulica (GWh/día)" },
  { key: "gen:thermal", label: "Generación térmica (GWh/día)" },
];

function Overview({ store, range, resolution, inflowUnit, buckets }: BoardData) {
  const energy = resolution === "daily" ? "GWh/día" : "GWh/mes";
  const chart = { buckets, resolution };
  return (
    <>
      <div className="board-title">
        <h1>Condición del sistema</h1>
        <p>Variación frente al promedio de los 10 días anteriores{resolution === "monthly" && " · datos diarios"}</p>
      </div>
      <div className="kpi-grid">
        {METRICS.map(({ key, kind, ...metric }) => (
          <MetricCard key={key} {...metric} end={range.end} kpi={kpi(store, key, range.start, range.end, kind)} />
        ))}
      </div>
      <div className="pair pair-tall">
        <SeriesChart {...chart} title="Demanda del sistema" unit={energy} axisLabel={energy} showProvisional
          series={[{ key: "demand", label: `Demanda (${energy})`, color: COLORS.demand }]} />
        <SystemInflowChart {...chart} inflowUnit={inflowUnit} />
      </div>
      <div className="pair">
        <SeriesChart {...chart} title="Volumen útil del sistema" unit="%" axisLabel="%"
          series={[{ key: "volTotal", label: "Volumen útil (%)", color: COLORS.reservoir }]} />
        <SeriesChart {...chart} title="Precio de bolsa" unit="COP/kWh" axisLabel="COP/kWh"
          series={[
            { key: "priceRange", label: "Rango (Mín. – Máx.)", color: COLORS.spot, shape: "band", bounds: ["priceMin", "priceMax"] },
            { key: "priceAvg", label: "Precio promedio (COP/kWh)", color: COLORS.spot },
          ]} />
      </div>
      <div className="overview-bottom">
        <SeriesChart {...chart} title="Generación por tecnología" unit={energy} axisLabel={energy}
          series={TECHNOLOGIES.map(({ id, label, color }) => ({ key: `gen:${id}`, label, color, shape: "stack" }))} />
        <section className="card table-card">
          <div className="card-head"><h2>Promedio últimos 7 días</h2></div>
          <SummaryTable caption="Promedio diario de los últimos 7 días con datos" columns={["Variable", "Promedio"]}
            rows={SUMMARY.map(({ key, label, percent }) => {
              const average = sevenDayAverage(store, key, range.end);
              const window = average && `${formatShortDay(average.from)} – ${formatShortDay(average.to)}`;
              return {
                id: key, name: label,
                note: average ? `${window}${average.count < 7 ? ` (${average.count} de 7 días)` : ""}` : undefined,
                cells: [average ? `${formatNumber(average.value)}${percent ? " %" : ""}` : "N/D"],
              };
            })} />
        </section>
      </div>
    </>
  );
}

export function OverviewBoard() {
  return <BoardFrame>{(data) => <Overview {...data} />}</BoardFrame>;
}
