/**
 * All dashboard calculations, free of React so they can be tested on their own.
 *
 * Records become one wide row per date. Keys: demand, inflow, inflowMean, inflowPct,
 * volTotal, volPartial, priceAvg, priceMin, priceMax, gen, and per entity
 * gen:<technology>, regionIn/regionMean/regionPct/regionVol:<region>,
 * river/riverMean/riverPct:<river>, reservoir:<reservoir>.
 * Ratios are stored as fractions and become percentages here, exactly once.
 */
import { addDays, addMonths, daysInMonth, eachDay, eachMonth, monthEnd, monthOf } from "./dates.ts";
import { technologyId } from "./mappings.ts";
import type { DashboardPayload, Datasets, Resolution } from "./types.ts";

export type Row = Record<string, number | null>;
export type Coverage = { days: number; of: number; asOf: string };

export type Bucket = {
  date: string;
  values: Row;
  /** Daily view: demand is still being corrected by XM. Monthly view: number of such days. */
  provisionalDays: number;
  /** Monthly view only: days with data behind each value. */
  coverage?: Record<string, Coverage>;
};

export type Store = {
  daily: Map<string, Row>;
  monthly: Map<string, Row>;
  first: string | null;
  last: string | null;
};

/** XM first publishes the newest demand days far too low. Normal days are at 97 % of generation or more. */
const PROVISIONAL_DEMAND_SHARE = 0.7;
const KPI_REFERENCE_DAYS = 10;
const SUMMARY_SIZE = 7;

const valid = (value: unknown): number | null => (typeof value === "number" && Number.isFinite(value) ? value : null);
const percent = (ratio: unknown) => {
  const value = valid(ratio);
  return value === null ? null : value * 100;
};

function toRows(data: Partial<Datasets>): Map<string, Row> {
  const rows = new Map<string, Row>();
  const row = (date: string) => {
    let found = rows.get(date);
    if (!found) rows.set(date, (found = {}));
    return found;
  };
  for (const r of data.demand ?? []) row(r.date).demand = valid(r.demand_gwh);
  for (const r of data.inflow_system ?? []) {
    Object.assign(row(r.date), {
      inflow: valid(r.inflow_gwh), inflowMean: valid(r.historical_mean_gwh), inflowPct: percent(r.inflow_ratio),
    });
  }
  for (const r of data.inflow_region ?? []) {
    Object.assign(row(r.date), {
      [`regionIn:${r.region}`]: valid(r.inflow_gwh), [`regionMean:${r.region}`]: valid(r.historical_mean_gwh),
      [`regionPct:${r.region}`]: percent(r.inflow_ratio),
    });
  }
  for (const r of data.inflow_relevant ?? []) {
    Object.assign(row(r.date), {
      [`river:${r.river}`]: valid(r.inflow_gwh), [`riverMean:${r.river}`]: valid(r.historical_mean_gwh),
      [`riverPct:${r.river}`]: percent(r.inflow_ratio),
    });
  }
  for (const r of data.volume_system ?? []) {
    Object.assign(row(r.date), { volTotal: percent(r.system_ratio), volPartial: percent(r.partial_ratio) });
  }
  for (const r of data.volume_region ?? []) row(r.date)[`regionVol:${r.region}`] = percent(r.volume_ratio);
  for (const r of data.volume_relevant ?? []) row(r.date)[`reservoir:${r.reservoir}`] = percent(r.volume_ratio);
  for (const r of data.spot ?? []) {
    Object.assign(row(r.date), {
      priceAvg: valid(r.price_avg), priceMin: valid(r.price_min), priceMax: valid(r.price_max),
    });
  }
  for (const r of data.generation_technology ?? []) {
    const energy = valid(r.generation_gwh);
    if (energy === null) continue;
    const target = row(r.date);
    const key = `gen:${technologyId(r.technology)}`;
    target[key] = (target[key] ?? 0) + energy;
    target.gen = (target.gen ?? 0) + energy;
  }
  return rows;
}

export function buildStore(payload: Pick<DashboardPayload, "daily" | "monthly">): Store {
  const daily = toRows(payload.daily);
  const dates = [...daily.keys()].sort();
  return { daily, monthly: toRows(payload.monthly), first: dates[0] ?? null, last: dates.at(-1) ?? null };
}

export function isProvisional(row: Row | undefined): boolean {
  return row?.demand != null && row.gen != null && row.demand < PROVISIONAL_DEMAND_SHARE * row.gen;
}

/** Daily value for indicators: provisional demand counts as not available yet. */
function usable(row: Row | undefined, key: string): number | null {
  return key === "demand" && isProvisional(row) ? null : row?.[key] ?? null;
}

const mean = (values: number[]) => values.reduce((sum, value) => sum + value, 0) / values.length;

// ------------------------------- Monthly buckets ------------------------------

const RATIOS: Record<string, [string, string]> = {
  inflowPct: ["inflow", "inflowMean"], regionPct: ["regionIn", "regionMean"], riverPct: ["river", "riverMean"],
};

/** Same rules as the backend: energy adds up, volume is the last snapshot, prices average / min / max. */
function aggregate(key: string, values: number[]): number {
  const [kind] = key.split(":");
  if (kind === "volTotal" || kind === "volPartial" || kind === "regionVol" || kind === "reservoir") return values.at(-1)!;
  if (kind === "priceAvg") return mean(values);
  if (kind === "priceMin") return Math.min(...values);
  if (kind === "priceMax") return Math.max(...values);
  return values.reduce((sum, value) => sum + value, 0);
}

export function aggregateDays(store: Store, from: string, to: string): { values: Row; coverage: Record<string, Coverage>; provisionalDays: number } {
  const observed = new Map<string, { values: number[]; asOf: string }>();
  let provisionalDays = 0;
  for (const day of eachDay(from, to)) {
    const row = store.daily.get(day);
    if (!row) continue;
    if (isProvisional(row)) provisionalDays += 1;
    for (const [key, value] of Object.entries(row)) {
      if (value === null) continue;
      const entry = observed.get(key) ?? { values: [], asOf: day };
      entry.values.push(value);
      entry.asOf = day;
      observed.set(key, entry);
    }
  }
  const values: Row = {};
  const coverage: Record<string, Coverage> = {};
  for (const [key, entry] of observed) {
    values[key] = aggregate(key, entry.values);
    coverage[key] = { days: entry.values.length, of: daysInMonth(from), asOf: entry.asOf };
  }
  for (const key of Object.keys(values)) {
    const [kind = "", entity] = key.split(":");
    const parts = RATIOS[kind];
    if (parts) {
      const [actual, reference] = parts.map((part) => values[entity ? `${part}:${entity}` : part]);
      values[key] = actual != null && reference ? (100 * actual) / reference : null;
    }
    // A technology may be absent on some days; what matters is the days with any generation.
    if (kind === "gen" && coverage.gen) coverage[key] = coverage.gen;
  }
  return { values, coverage, provisionalDays };
}

function monthBucket(store: Store, month: string, start: string, end: string): Bucket {
  const from = start > month ? start : month;
  const to = end < monthEnd(month) ? end : monthEnd(month);
  const computed = aggregateDays(store, from, to);
  const whole = from === month && to === monthEnd(month);
  // A month cut by the selected dates is recalculated from its days; a whole one uses the stored value.
  const values = whole ? { ...computed.values, ...store.monthly.get(month) } : computed.values;
  return { date: month, values, coverage: computed.coverage, provisionalDays: computed.provisionalDays };
}

/** One bucket per day or month of the selection, missing dates included so gaps stay visible. */
export function buildBuckets(store: Store, resolution: Resolution, start: string, end: string): Bucket[] {
  if (!store.first) return [];
  const from = start > store.first ? start : store.first;
  if (from > end) return [];
  if (resolution === "monthly") {
    // The selection's own start decides what is partial, not the first date with data.
    return eachMonth(from, end).map((month) => monthBucket(store, month, start, end));
  }
  return eachDay(from, end).map((date) => {
    const row = store.daily.get(date);
    return { date, values: row ?? {}, provisionalDays: isProvisional(row) ? 1 : 0 };
  });
}

export function isPartial(bucket: Bucket, key: string): boolean {
  const coverage = bucket.coverage?.[key];
  return coverage !== undefined && coverage.days < coverage.of;
}

// ------------------------------- Indicators ------------------------------

export type ChangeKind = "relative" | "absolute";
export type Kpi = { value: number; date: string; change: number | null; referenceDays: number };

/** Latest day with a usable value between two dates, both included. */
function latestDay(store: Store, key: string, start: string, end: string): string | null {
  if (!store.first) return null;
  const from = start > store.first ? start : store.first;
  return eachDay(from, end).findLast((day) => usable(store.daily.get(day), key) !== null) ?? null;
}

/** Latest daily value of the selection against the mean of the ten calendar days before it. */
export function kpi(store: Store, key: string, start: string, end: string, kind: ChangeKind): Kpi | null {
  const date = latestDay(store, key, start, end);
  if (!date) return null;
  const value = usable(store.daily.get(date), key)!;
  const reference = eachDay(addDays(date, -KPI_REFERENCE_DAYS), addDays(date, -1))
    .map((day) => usable(store.daily.get(day), key))
    .filter((item) => item !== null);
  let change: number | null = null;
  if (reference.length > 0) {
    const base = mean(reference);
    if (kind === "absolute") change = value - base;
    else if (base !== 0) change = (100 * (value - base)) / base;
  }
  return { value, date, change, referenceDays: reference.length };
}

export type Average = { value: number; count: number; from: string; to: string; partial: boolean };

/** Mean of the seven calendar days ending on the latest day with data, up to `end`. */
export function sevenDayAverage(store: Store, key: string, end: string): Average | null {
  const to = store.first && latestDay(store, key, store.first, end);
  if (!to) return null;
  const from = addDays(to, 1 - SUMMARY_SIZE);
  const values = eachDay(from, to).map((day) => usable(store.daily.get(day), key)).filter((item) => item !== null);
  return { value: mean(values), count: values.length, from, to, partial: false };
}

/** Mean of the last seven daily or monthly records with data, up to `end`. */
export function lastRecordsAverage(buckets: Bucket[], key: string): Average | null {
  const found = buckets.filter((bucket) => bucket.values[key] != null).slice(-SUMMARY_SIZE);
  const [first, last] = [found[0], found.at(-1)];
  if (!first || !last) return null;
  return {
    value: mean(found.map((bucket) => bucket.values[key]!)),
    count: found.length, from: first.date, to: last.date, partial: found.some((bucket) => isPartial(bucket, key)),
  };
}

/** Buckets that feed the "últimos 7 registros" tables: they may start before the selection. */
export function summaryBuckets(store: Store, resolution: Resolution, end: string): Bucket[] {
  const from = resolution === "monthly" ? addMonths(end, -11) : addDays(end, -30);
  return buildBuckets(store, resolution, from, end);
}

/** Dates shown until the user picks others: 30 days, or up to 12 months of history. */
export function defaultRange(store: Store, resolution: Resolution): { start: string; end: string } | null {
  if (!store.first || !store.last) return null;
  const start = resolution === "monthly" ? addMonths(monthOf(store.last), -11) : addDays(store.last, -29);
  return { start: start > store.first ? start : store.first, end: store.last };
}
