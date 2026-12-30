"use client";

import { useState } from "react";
import { lastRecordsAverage, summaryBuckets, type Average, type Bucket } from "@/lib/analytics";
import { formatMonth, formatShortDay } from "@/lib/dates";
import { formatNumber } from "@/lib/format";
import { COLORS, REGIONS, RESERVOIRS, RIVERS } from "@/lib/mappings";
import type { Resolution } from "@/lib/types";
import { BoardFrame, type BoardData } from "./BoardFrame";
import { Segmented } from "./Segmented";
import { SeriesChart, type Series } from "./SeriesChart";
import { SummaryTable, type SummaryRow } from "./SummaryTable";
import { inflowScale, SystemInflowChart } from "./SystemInflowChart";

type Scope = "system" | "region" | "relevant";
type VolumeMode = "volTotal" | "volPartial";

const SCOPES = [{ value: "system", label: "Sistema" }, { value: "region", label: "Regional" }, { value: "relevant", label: "Relevantes" }] as const;
const VOLUME_MODES = [{ value: "volTotal", label: "Reserva Total" }, { value: "volPartial", label: "Reserva Parcial" }] as const;

/** Up to 105 % so a full reservoir does not touch the top edge. */
const SYSTEM_VOLUME_AXIS: { domain: [number, number]; ticks: number[] } = { domain: [0, 105], ticks: [0, 25, 50, 75, 100] };

const lines = (prefix: string, entities: { id: string; label: string; color: string }[]): Series[] =>
  entities.map(({ id, label, color }) => ({ key: `${prefix}:${id}`, label, color }));

/** What the averages cover, e.g. "7 registros: 23 dic – 29 dic". */
function describe(averages: (Average | null)[], resolution: Resolution): string {
  const found = averages.filter((average) => average !== null);
  if (found.length === 0) return "Sin registros disponibles";
  const format = resolution === "monthly" ? formatMonth : formatShortDay;
  const from = found.map((average) => average.from).sort()[0]!;
  const to = found.map((average) => average.to).sort().at(-1)!;
  const count = Math.min(...found.map((average) => average.count));
  return `${count} ${count === 1 ? "registro" : "registros"}: ${format(from)} – ${format(to)}${found.some((average) => average.partial) ? ", incluye meses parciales" : ""}`;
}

const show = (average: Average | null, suffix = "") => (average ? `${formatNumber(average.value)}${suffix}` : "N/D");

function InflowSummary({ buckets, resolution }: { buckets: Bucket[]; resolution: Resolution }) {
  const [scope, setScope] = useState<Scope>("region");
  const unit = resolution === "daily" ? "GWh/día" : "GWh/mes";
  const averages: (Average | null)[] = [];
  const cells = (energyKey: string, percentKey: string) => {
    const [energy, percent] = [lastRecordsAverage(buckets, energyKey), lastRecordsAverage(buckets, percentKey)];
    averages.push(energy);
    return [show(energy), show(percent, " %")];
  };
  const views: Record<Scope, () => { columns: string[]; rows: SummaryRow[] }> = {
    system: () => ({
      columns: ["Nombre", unit, "% media histórica"],
      rows: [{ id: "system", name: "Sistema", cells: cells("inflow", "inflowPct") }],
    }),
    region: () => ({
      columns: ["Región", unit, "% media histórica"],
      rows: REGIONS.map(({ id, label, rivers }) => ({
        id, name: label, note: rivers.join(" · ") || undefined, cells: cells(`regionIn:${id}`, `regionPct:${id}`),
      })),
    }),
    relevant: () => ({
      columns: ["Río", "Región", unit, "% media histórica"],
      rows: RIVERS.map(({ id, label, region }) => ({ id, name: label, cells: [region, ...cells(`river:${id}`, `riverPct:${id}`)] })),
    }),
  };
  const { columns, rows } = views[scope]();
  return (
    <section className="card table-card">
      <div className="card-head">
        <h2>Aportes · promedio últimos 7 registros</h2>
        <Segmented label="Detalle de aportes" options={SCOPES} value={scope} onChange={setScope} />
      </div>
      <SummaryTable caption="Aportes, promedio de los últimos 7 registros" columns={columns} rows={rows} />
      <p className="table-note">{describe(averages, resolution)}</p>
    </section>
  );
}

function ReservoirSummary({ buckets, resolution, mode }: { buckets: Bucket[]; resolution: Resolution; mode: VolumeMode }) {
  const [scope, setScope] = useState<Scope>("relevant");
  const sources: Record<Scope, { key: string; label: string }[]> = {
    system: [{ key: mode, label: mode === "volTotal" ? "Sistema (Total XM)" : "Sistema (Parcial)" }],
    region: REGIONS.map(({ id, label }) => ({ key: `regionVol:${id}`, label })),
    relevant: RESERVOIRS.map(({ id, label }) => ({ key: `reservoir:${id}`, label })),
  };
  const rows = sources[scope].map((source) => ({ ...source, average: lastRecordsAverage(buckets, source.key) }));
  return (
    <section className="card table-card">
      <div className="card-head">
        <h2>Embalses · promedio últimos 7 registros</h2>
        <Segmented label="Detalle de embalses" options={SCOPES} value={scope} onChange={setScope} />
      </div>
      <SummaryTable caption="Embalses, promedio de los últimos 7 registros" columns={[scope === "region" ? "Región" : "Nombre", "Volumen útil (%)"]}
        rows={rows.map(({ key, label, average }) => ({ id: key, name: label, cells: [show(average, " %")] }))} />
      <p className="table-note">{describe(rows.map((row) => row.average), resolution)}</p>
    </section>
  );
}

function Hydrology({ store, range, resolution, inflowUnit, buckets }: BoardData) {
  const [mode, setMode] = useState<VolumeMode>("volTotal");
  const isPercent = inflowUnit === "percent";
  const chart = { buckets, resolution };
  const inflow = { ...chart, ...inflowScale(inflowUnit, resolution) };
  const summary = { buckets: summaryBuckets(store, resolution, range.end), resolution };
  return (
    <>
      <h1 className="sr-only">Aportes y embalses</h1>
      <div className="hydro">
        <div className="hydro-column">
          <h2 className="section-bar">Aportes hídricos</h2>
          <SystemInflowChart {...chart} inflowUnit={inflowUnit} />
          <SeriesChart {...inflow} title="Aportes regionales" series={lines(isPercent ? "regionPct" : "regionIn", REGIONS)} />
          <SeriesChart {...inflow} title="Ríos relevantes" series={lines(isPercent ? "riverPct" : "river", RIVERS)} />
          <InflowSummary {...summary} />
        </div>
        <div className="hydro-column">
          <h2 className="section-bar">Volumen de embalses</h2>
          <SeriesChart {...chart} key={mode} title="Volumen útil del sistema" unit="%" axisLabel="Volumen útil (%)" axis={SYSTEM_VOLUME_AXIS}
            action={<Segmented label="Cálculo del volumen" options={VOLUME_MODES} value={mode} onChange={setMode} />}
            series={[{ key: mode, label: mode === "volTotal" ? "Volumen útil del sistema (%)" : "Volumen útil parcial (%)", color: COLORS.reservoir }]} />
          <SeriesChart {...chart} title="Volumen regional" unit="%" axisLabel="Volumen útil (%)" series={lines("regionVol", REGIONS)} />
          <SeriesChart {...chart} title="Embalses relevantes" unit="%" axisLabel="Volumen útil (%)" series={lines("reservoir", RESERVOIRS)} />
          <ReservoirSummary {...summary} mode={mode} />
        </div>
      </div>
    </>
  );
}

export function HydrologyBoard() {
  return <BoardFrame>{(data) => <Hydrology {...data} />}</BoardFrame>;
}
