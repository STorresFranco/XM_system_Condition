import type { Bucket } from "@/lib/analytics";
import { COLORS } from "@/lib/mappings";
import type { InflowUnit, Resolution } from "@/lib/types";
import { SeriesChart, type Series } from "./SeriesChart";

/** Unit, axis title and guide line shared by every inflow chart. */
export function inflowScale(inflowUnit: InflowUnit, resolution: Resolution) {
  const energy = resolution === "daily" ? "GWh/día" : "GWh/mes";
  return inflowUnit === "percent" ? { unit: "%", axisLabel: "% media histórica", guide: 100 } : { unit: energy, axisLabel: energy };
}

export function SystemInflowChart({ buckets, resolution, inflowUnit }: { buckets: Bucket[]; resolution: Resolution; inflowUnit: InflowUnit }) {
  const scale = inflowScale(inflowUnit, resolution);
  const series: Series[] = inflowUnit === "percent"
    ? [{ key: "inflowPct", label: "Aportes (% media histórica)", color: COLORS.inflow }]
    : [
      { key: "inflow", label: `Aportes (${scale.unit})`, color: COLORS.inflow },
      { key: "inflowMean", label: `Media histórica (${scale.unit})`, color: COLORS.historical, dashed: true },
    ];
  return <SeriesChart title="Aportes del sistema" buckets={buckets} resolution={resolution} {...scale} series={series} />;
}
