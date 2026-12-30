"use client";

import type { ReactNode } from "react";
import { buildBuckets, type Bucket, type Store } from "@/lib/analytics";
import type { InflowUnit, Resolution } from "@/lib/types";
import { useDashboard, type Range } from "./DashboardProvider";

export type BoardData = { store: Store; range: Range; resolution: Resolution; inflowUnit: InflowUnit; buckets: Bucket[] };

/** Shared loading, error and empty states; the board renders only with real data. */
export function BoardFrame({ children }: { children: (data: BoardData) => ReactNode }) {
  const { store, range, resolution, inflowUnit, isLoading, error, retry } = useDashboard();
  const failure = error && (
    <div className="message" role="alert">
      <p>{error}</p>
      <button type="button" onClick={retry}>Reintentar</button>
    </div>
  );
  if (!store) {
    return failure || (
      <div className="skeleton" role="status" aria-label="Cargando datos">
        {Array.from({ length: 6 }, (_, index) => <div key={index} className="card" />)}
      </div>
    );
  }
  if (!range) return <div className="message"><p>No hay datos disponibles.</p></div>;
  return (
    <>
      {failure}
      <div className="board" aria-busy={isLoading}>
        {children({ store, range, resolution, inflowUnit, buckets: buildBuckets(store, resolution, range.start, range.end) })}
      </div>
    </>
  );
}
