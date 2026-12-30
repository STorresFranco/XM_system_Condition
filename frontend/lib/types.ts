export type Resolution = "daily" | "monthly";
/** How inflow charts are drawn: GWh, or percent of the historical mean. */
export type InflowUnit = "energy" | "percent";

type Dated = { date: string };
type Num = number | null;

/** Response of the FastAPI `/data` endpoint, limited to the fields the boards use. */
export type Datasets = {
  demand: (Dated & { demand_gwh: Num })[];
  inflow_system: (Dated & { inflow_gwh: Num; historical_mean_gwh: Num; inflow_ratio: Num })[];
  inflow_region: (Dated & { region: string; inflow_gwh: Num; historical_mean_gwh: Num; inflow_ratio: Num })[];
  inflow_relevant: (Dated & { river: string; inflow_gwh: Num; historical_mean_gwh: Num; inflow_ratio: Num })[];
  volume_system: (Dated & { system_ratio: Num; partial_ratio: Num })[];
  volume_region: (Dated & { region: string; volume_ratio: Num })[];
  volume_relevant: (Dated & { reservoir: string; volume_ratio: Num })[];
  spot: (Dated & { price_avg: Num; price_min: Num; price_max: Num })[];
  generation_technology: (Dated & { technology: string; generation_gwh: Num })[];
};

export const DATASET_NAMES = [
  "demand", "inflow_system", "inflow_region", "inflow_relevant", "volume_system",
  "volume_region", "volume_relevant", "spot", "generation_technology",
] as const satisfies readonly (keyof Datasets)[];

/** Response of this app's own `/api/dashboard` route. */
export type DashboardPayload = {
  daily: Partial<Datasets>;
  monthly: Partial<Datasets>;
  /** End of the last successful update, or null when unknown. */
  updatedAt: string | null;
};
