import assert from "node:assert/strict";
import { test } from "node:test";
import {
  aggregateDays, buildBuckets, buildStore, defaultRange, isPartial, kpi, lastRecordsAverage, sevenDayAverage, summaryBuckets,
} from "../lib/analytics.ts";
import { addDays, addMonths, eachDay, formatDay, formatTimestamp, isIsoDate, monthEnd } from "../lib/dates.ts";
import { formatNumber, formatSigned } from "../lib/format.ts";

const days = eachDay("2026-11-20", "2026-12-10"); // 21 days
const near = (actual: number | null | undefined, expected: number) =>
  assert.ok(actual != null && Math.abs(actual - expected) < 1e-9, `${actual} is not ${expected}`);

/** Demand is 100, 101, ... 120; the last two days are published far too low. */
function sample() {
  return buildStore({
    daily: {
      demand: days.map((date, i) => ({ date, demand_gwh: i >= 19 ? 25 : 100 + i })),
      generation_technology: days.flatMap((date) => [
        { date, technology: "HIDRAULICA", generation_gwh: 80 },
        { date, technology: "COGENERADOR", generation_gwh: 2 },
        { date, technology: "UNKNOWN", generation_gwh: 1 },
      ]),
      inflow_system: days.map((date, i) => ({ date, inflow_gwh: i, historical_mean_gwh: 10 + i, inflow_ratio: i / (10 + i) })),
      volume_system: days.map((date, i) => ({ date, system_ratio: 0.5 + i / 100, partial_ratio: null })),
      spot: days.filter((date) => date !== "2026-12-05").map((date, i) => ({ date, price_avg: 300 + i, price_min: 200 - i, price_max: 500 + i })),
    },
    monthly: { demand: [{ date: "2026-11-01", demand_gwh: 9999 }] },
  });
}

test("KPI compares the latest final day with the ten days before it", () => {
  const demand = kpi(sample(), "demand", "2026-12-01", "2026-12-10", "relative")!;
  assert.equal(demand.date, "2026-12-08"); // The 9th and 10th are provisional.
  assert.equal(demand.value, 118);
  near(demand.change, (100 * (118 - 112.5)) / 112.5); // Mean of 108 ... 117.
  assert.equal(demand.referenceDays, 10);
});

test("KPI uses points and COP/kWh as absolute changes, and skips missing days", () => {
  near(kpi(sample(), "volTotal", "2026-12-10", "2026-12-10", "absolute")!.change, 5.5);
  const price = kpi(sample(), "priceAvg", "2026-12-01", "2026-12-10", "absolute")!;
  assert.equal(price.referenceDays, 9);
});

test("KPI without data or with a zero reference has no invented change", () => {
  assert.equal(kpi(sample(), "demand", "2026-12-09", "2026-12-10", "relative"), null);
  assert.equal(kpi(sample(), "demand", "2020-01-01", "2020-01-05", "relative"), null);
  const first = kpi(sample(), "demand", "2026-11-20", "2026-11-20", "relative")!;
  assert.deepEqual([first.change, first.referenceDays], [null, 0]);
  const zero = buildStore({ daily: { demand: [{ date: "2026-12-01", demand_gwh: 0 }, { date: "2026-12-02", demand_gwh: 5 }] }, monthly: {} });
  assert.equal(kpi(zero, "demand", "2026-12-01", "2026-12-02", "relative")!.change, null);
});

test("seven-day average covers calendar days and ignores provisional and missing ones", () => {
  const demand = sevenDayAverage(sample(), "demand", "2026-12-10")!;
  assert.deepEqual([demand.from, demand.to, demand.value], ["2026-12-02", "2026-12-08", 115]);
  assert.equal(sevenDayAverage(sample(), "priceAvg", "2026-12-10")!.count, 6);
});

test("a month cut by the selection is recalculated, a whole month uses the stored value", () => {
  const [november, december] = buildBuckets(sample(), "monthly", "2026-11-01", "2026-12-08");
  assert.equal(november!.values.demand, 9999);
  assert.equal(december!.values.demand, eachDay("2026-12-01", "2026-12-08").reduce((sum, _, i) => sum + 111 + i, 0));
  assert.equal(isPartial(december!, "demand"), true);
  const [cut] = buildBuckets(sample(), "monthly", "2026-11-29", "2026-11-30");
  assert.equal(cut!.values.demand, 109 + 110);
});

test("monthly rules: ratio of sums, last volume, price mean and extremes", () => {
  const { values, coverage, provisionalDays } = aggregateDays(sample(), "2026-12-01", "2026-12-10");
  near(values.inflowPct, (100 * 155) / 255);
  near(values.volTotal, 70);
  assert.equal(coverage.volTotal!.asOf, "2026-12-10");
  assert.equal(coverage.priceAvg!.days, 9);
  assert.equal(values.priceMin, 181);
  assert.equal(values.priceMax, 519);
  assert.equal(provisionalDays, 2);
});

test("cogeneration and unknown technologies stay in 'other'", () => {
  const row = sample().daily.get("2026-12-01")!;
  assert.deepEqual([row["gen:hydro"], row["gen:other"], row.gen], [80, 3, 83]);
});

test("missing days stay as empty buckets, never zero", () => {
  const bucket = buildBuckets(sample(), "daily", "2026-12-01", "2026-12-10").find((item) => item.date === "2026-12-05")!;
  assert.equal(bucket.values.priceAvg ?? null, null);
});

test("last seven records follow the resolution", () => {
  const daily = lastRecordsAverage(summaryBuckets(sample(), "daily", "2026-12-10"), "inflow")!;
  assert.deepEqual([daily.count, daily.value], [7, 17]);
  const monthly = lastRecordsAverage(summaryBuckets(sample(), "monthly", "2026-12-10"), "inflow")!;
  assert.deepEqual([monthly.count, monthly.partial], [2, true]);
});

test("default range is clipped to the available history", () => {
  assert.deepEqual(defaultRange(sample(), "daily"), { start: "2026-11-20", end: "2026-12-10" });
});

test("dates and numbers", () => {
  assert.equal(addDays("2026-12-31", 1), "2027-01-01");
  assert.equal(addMonths("2026-12-15", 1), "2027-01-01");
  assert.equal(addMonths("2026-01-31", -1), "2025-12-01");
  assert.equal(monthEnd("2028-02-10"), "2028-02-29");
  assert.equal(isIsoDate("2026-02-30"), false);
  assert.equal(formatDay("2026-12-01"), "01 dic 2026");
  assert.equal(formatTimestamp("2026-12-31T03:05:00+00:00"), "30 dic 2026, 22:05");
  assert.equal(formatNumber(1234.56), "1.234,6");
  assert.equal(formatSigned(-27.9), "−27,9");
  assert.equal(formatSigned(-0.01), "0,0");
  assert.equal(formatSigned(2.5), "+2,5");
});
