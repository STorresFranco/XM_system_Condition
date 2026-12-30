"use client";

import { usePathname, useSearchParams } from "next/navigation";
import { createContext, use, useEffect, useMemo, useState, type ReactNode } from "react";
import { buildStore, defaultRange, type Store } from "@/lib/analytics";
import { addDays, addMonths, daysBetween, isIsoDate, monthOf, todayInBogota } from "@/lib/dates";
import type { DashboardPayload, InflowUnit, Resolution } from "@/lib/types";

export type Range = { start: string; end: string };
export const MAX_RANGE_DAYS = 731;

type Loaded = { from: string; store: Store; updatedAt: string | null };

type Dashboard = {
  resolution: Resolution;
  setResolution: (resolution: Resolution) => void;
  inflowUnit: InflowUnit;
  setInflowUnit: (unit: InflowUnit) => void;
  /** Null until the first data arrives. */
  range: Range | null;
  /** Null goes back to the default dates. */
  setRange: (range: Range | null) => void;
  isCustomRange: boolean;
  store: Store | null;
  updatedAt: string | null;
  isLoading: boolean;
  error: string | null;
  retry: () => void;
};

const DashboardContext = createContext<Dashboard | null>(null);

export function useDashboard(): Dashboard {
  const dashboard = use(DashboardContext);
  if (!dashboard) throw new Error("useDashboard must be used inside DashboardProvider");
  return dashboard;
}

function rangeFromUrl(params: URLSearchParams): Range | null {
  const [start, end] = [params.get("desde") ?? "", params.get("hasta") ?? ""];
  const isValid = isIsoDate(start) && isIsoDate(end) && start <= end
    && end <= todayInBogota() && daysBetween(start, end) <= MAX_RANGE_DAYS && start >= addMonths(todayInBogota(), -24);
  return isValid ? { start, end } : null;
}

/** First month to download: the last 12 months, or earlier when the selection needs it. */
function firstMonth(range: Range | null): string {
  const usual = addMonths(todayInBogota(), -12);
  if (!range) return usual;
  const needed = [monthOf(addDays(range.start, -10)), addMonths(range.end, -6)].sort()[0]!;
  return needed < usual ? needed : usual;
}

/** Holds the filters and the data for both boards, so changing board never reloads or resets anything. */
export function DashboardProvider({ children }: { children: ReactNode }) {
  const params = useSearchParams();
  const pathname = usePathname();
  const [resolution, setResolution] = useState<Resolution>(() => (params.get("vista") === "mensual" ? "monthly" : "daily"));
  const [inflowUnit, setInflowUnit] = useState<InflowUnit>(() => (params.get("aportes") === "mh" ? "percent" : "energy"));
  const [custom, setRange] = useState<Range | null>(() => rangeFromUrl(params));
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [failure, setFailure] = useState<{ from: string; message: string } | null>(null);
  const [attempt, setAttempt] = useState(0);

  const needed = firstMonth(custom);
  // Data that already starts early enough is reused.
  const from = loaded && loaded.from <= needed ? loaded.from : needed;
  const isLoaded = loaded?.from === from;

  useEffect(() => {
    if (isLoaded) return;
    const controller = new AbortController();
    fetch(`/api/dashboard?from=${from}`, { signal: controller.signal })
      .then(async (response) => {
        const body = (await response.json().catch(() => null)) as (DashboardPayload & { error?: string }) | null;
        if (!response.ok || !body?.daily) throw new Error(body?.error ?? "La respuesta del servidor no es válida.");
        setLoaded({ from, store: buildStore(body), updatedAt: body.updatedAt });
        setFailure(null);
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        const message = error instanceof TypeError || !(error instanceof Error) ? "No hay conexión con el servidor." : error.message;
        setFailure({ from, message });
      });
    return () => controller.abort();
  }, [from, isLoaded, attempt]);

  // The URL mirrors the filters, so a link or a reload opens the same view.
  useEffect(() => {
    const query = new URLSearchParams();
    if (custom) {
      query.set("desde", custom.start);
      query.set("hasta", custom.end);
    }
    if (resolution === "monthly") query.set("vista", "mensual");
    if (inflowUnit === "percent") query.set("aportes", "mh");
    const search = query.size > 0 ? `?${query}` : "";
    if (window.location.search !== search) window.history.replaceState(null, "", `${pathname}${search}`);
  }, [custom, resolution, inflowUnit, pathname]);

  const store = loaded?.store ?? null;
  const range = useMemo(() => custom ?? (store && defaultRange(store, resolution)), [custom, store, resolution]);
  const error = !isLoaded && failure?.from === from ? failure.message : null;

  return (
    <DashboardContext value={{
      resolution, setResolution, inflowUnit, setInflowUnit, range, setRange, isCustomRange: custom !== null, store,
      updatedAt: loaded?.updatedAt ?? null, isLoading: !isLoaded && !error, error,
      retry: () => {
        setFailure(null);
        setAttempt((value) => value + 1);
      },
    }}>
      {children}
    </DashboardContext>
  );
}
