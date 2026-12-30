import type { LucideIcon } from "lucide-react";
import type { CSSProperties } from "react";
import type { Kpi } from "@/lib/analytics";
import { formatDay, formatShortDay } from "@/lib/dates";
import { formatNumber, formatSigned } from "@/lib/format";

type Props = { label: string; icon: LucideIcon; color: string; unit: string; unitNote?: string; changeUnit: string; kpi: Kpi | null; end: string };

export function MetricCard({ label, icon: Icon, color, unit, unitNote, changeUnit, kpi, end }: Props) {
  const change = kpi?.change ?? null;
  const text = change === null ? "N/D" : `${formatSigned(change)} ${changeUnit}`;
  const isFlat = change === null || !/[1-9]/.test(text);
  const detail = kpi
    ? `Dato diario del ${formatDay(kpi.date)}. Referencia: promedio de ${kpi.referenceDays} de los 10 días anteriores.`
    : "Sin datos en el período seleccionado";
  return (
    <article className="card metric" style={{ "--metric": color } as CSSProperties} title={detail}>
      <span className="metric-icon"><Icon aria-hidden size={22} /></span>
      <div className="metric-main">
        <h3>{label}{kpi && kpi.date !== end && <small> · {formatShortDay(kpi.date)}</small>}</h3>
        <p className="metric-value">
          {kpi ? <><strong>{formatNumber(kpi.value)}</strong> <span>{unit}</span>{unitNote && <small> {unitNote}</small>}</> : <strong>—</strong>}
        </p>
      </div>
      <p className="metric-change">
        {kpi ? <><b className={isFlat ? "flat" : change! > 0 ? "up" : "down"}>{!isFlat && <i aria-hidden />}{text}</b> vs. 10 días anteriores</> : "Sin datos en el período"}
      </p>
    </article>
  );
}
