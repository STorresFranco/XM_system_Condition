"use client";

import { CalendarDays } from "lucide-react";
import { useState } from "react";
import { addMonths, daysBetween, formatDay, isIsoDate, todayInBogota } from "@/lib/dates";
import { MAX_RANGE_DAYS, useDashboard, type Range } from "./DashboardProvider";
import { Segmented } from "./Segmented";

const RESOLUTIONS = [{ value: "daily", label: "Diario" }, { value: "monthly", label: "Mensual" }] as const;
const INFLOW_UNITS = [{ value: "energy", label: "GWh" }, { value: "percent", label: "%MH" }] as const;

function problem({ start, end }: Range, earliest: string, latest: string): string | null {
  if (!isIsoDate(start) || !isIsoDate(end)) return "Escribe una fecha válida.";
  if (start > end) return "La fecha inicial debe ser anterior o igual a la final.";
  if (end > latest) return `Solo hay datos hasta el ${formatDay(latest)}.`;
  if (start < earliest) return `Elige una fecha a partir del ${formatDay(earliest)}.`;
  if (daysBetween(start, end) > MAX_RANGE_DAYS) return "El período máximo es de dos años.";
  return null;
}

function DateField({ label, value, min, max, invalid, disabled, onChange }: {
  label: string; value: string; min?: string; max?: string; invalid: boolean; disabled: boolean; onChange: (value: string) => void;
}) {
  return (
    <label className="date-field">
      <span>{label}</span>
      <span className="date-input">
        <input type="date" value={value} min={min} max={max} disabled={disabled} aria-invalid={invalid}
          aria-describedby={invalid ? "filter-error" : undefined} onChange={(event) => onChange(event.target.value)} />
        {/* Same text for everyone: the native control follows the browser's language. */}
        <span aria-hidden className="date-text">{isIsoDate(value) ? formatDay(value) : "—"}</span>
      </span>
    </label>
  );
}

export function GlobalFilters() {
  const { range, setRange, isCustomRange, resolution, setResolution, inflowUnit, setInflowUnit, store } = useDashboard();
  // Only an invalid edit is kept here; a valid one is applied at once.
  const [draft, setDraft] = useState<Range | null>(null);
  const shown = draft ?? range;
  const latest = store?.last ?? undefined;
  const earliest = addMonths(todayInBogota(), -24);
  const error = draft && latest ? problem(draft, earliest, latest) : null;

  function edit(change: Partial<Range>) {
    if (!shown || !latest) return;
    const next = { ...shown, ...change };
    if (problem(next, earliest, latest)) {
      setDraft(next);
    } else {
      setDraft(null);
      setRange(next);
    }
  }

  return (
    <section className="filters" aria-label="Filtros">
      <CalendarDays aria-hidden size={20} />
      <DateField label="Desde" value={shown?.start ?? ""} min={earliest} max={latest} invalid={error !== null} disabled={!range}
        onChange={(start) => edit({ start })} />
      <DateField label="Hasta" value={shown?.end ?? ""} min={earliest} max={latest} invalid={error !== null} disabled={!range}
        onChange={(end) => edit({ end })} />
      <span className="divider" aria-hidden />
      <Segmented label="Resolución" options={RESOLUTIONS} value={resolution} onChange={setResolution} />
      <div className="filter-group" title="%MH: porcentaje de la media histórica">
        <span aria-hidden>Aportes</span>
        <Segmented label="Unidad de los aportes" options={INFLOW_UNITS} value={inflowUnit} onChange={setInflowUnit} />
      </div>
      {(isCustomRange || draft) && (
        <button type="button" className="text-button" onClick={() => { setDraft(null); setRange(null); }}>Restablecer fechas</button>
      )}
      {error && <p id="filter-error" role="alert" className="filter-error">{error}</p>}
      {!error && range && store?.first && range.start < store.first && (
        <p className="filter-note">Hay datos desde el {formatDay(store.first)}</p>
      )}
    </section>
  );
}
