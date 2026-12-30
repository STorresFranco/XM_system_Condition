import type { Bucket } from "@/lib/analytics";
import { COLORS } from "@/lib/mappings";
import type { Resolution } from "@/lib/types";
import { SeriesChart } from "./SeriesChart";

export function SystemInflowChart({ buckets, resolution }: { buckets: Bucket[]; resolution: Resolution }) {
  const unit = resolution === "daily" ? "GWh/día" : "GWh/mes";
  return (
    <SeriesChart title="Aportes del sistema" buckets={buckets} resolution={resolution} unit={unit} axisLabel={unit}
      series={[
        { key: "inflow", label: `Aportes (${unit})`, color: COLORS.inflow },
        { key: "inflowMean", label: `Media histórica (${unit})`, color: COLORS.historical, dashed: true },
      ]} />
  );
}
