/**
 * The only door between the browser and the backend. It adds the API key on the
 * server and always asks for the same datasets, so visitors cannot use it to run
 * arbitrary backend queries.
 */
import { addMonths, isIsoDate, monthOf, todayInBogota } from "@/lib/dates";
import { DATASET_NAMES, type DashboardPayload } from "@/lib/types";

export const dynamic = "force-dynamic";
export const maxDuration = 30;

const MAX_MONTHS = 26;
const TIMEOUT_MS = 25_000;

type StatusResponse = { datasets?: Record<string, { last_update?: { finished_at?: string; status?: string } | null }> };

function fail(status: number, message: string) {
  return Response.json({ error: message }, { status, headers: { "Cache-Control": "no-store" } });
}

function latestUpdate(status: StatusResponse | null): string | null {
  const times = DATASET_NAMES.flatMap((name) => {
    const update = status?.datasets?.[name]?.last_update;
    return update?.finished_at && update.status !== "FAILED" ? [update.finished_at] : [];
  });
  return times.sort((a, b) => Date.parse(a) - Date.parse(b)).at(-1) ?? null;
}

export async function GET(request: Request) {
  const { BACKEND_URL, API_KEY } = process.env;
  if (!BACKEND_URL || !API_KEY) {
    console.error("BACKEND_URL and API_KEY must be set (see .env.example)");
    return fail(503, "El servicio no está configurado.");
  }

  const today = todayInBogota();
  const from = new URL(request.url).searchParams.get("from") ?? "";
  // Whole months only: few distinct URLs, so a CDN can answer most visits.
  if (!isIsoDate(from) || from !== monthOf(from) || from > today || from < addMonths(today, -MAX_MONTHS)) {
    return fail(400, "El período solicitado no es válido.");
  }

  const query = new URLSearchParams([["start", from], ["end", today], ...DATASET_NAMES.map((name) => ["dataset", name])]);
  const base = `${BACKEND_URL.replace(/\/+$/, "")}/api/v1`;
  const options = { headers: { "X-API-Key": API_KEY }, cache: "no-store", signal: AbortSignal.timeout(TIMEOUT_MS) } as const;

  try {
    const [data, status] = await Promise.all([
      fetch(`${base}/data?${query}`, options),
      // The update time is a detail: without it the boards still work.
      fetch(`${base}/status`, options).then((r) => (r.ok ? (r.json() as Promise<StatusResponse>) : null)).catch(() => null),
    ]);
    if (!data.ok) {
      console.error(`Backend answered ${data.status} for /data`);
      return fail(502, "No fue posible consultar los datos.");
    }
    const { daily, monthly } = (await data.json()) as Partial<DashboardPayload>;
    if (!daily || !monthly) throw new Error("Unexpected /data response");
    const payload: DashboardPayload = { daily, monthly, updatedAt: latestUpdate(status) };
    return Response.json(payload, {
      headers: { "Cache-Control": "public, max-age=60, s-maxage=600, stale-while-revalidate=3600" },
    });
  } catch (error) {
    console.error("Backend request failed:", error instanceof Error ? error.message : error);
    return fail(502, "No fue posible consultar los datos.");
  }
}
