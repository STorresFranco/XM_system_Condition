const formatters = new Map<number, Intl.NumberFormat>();

/** Spanish (Colombia) number with a true minus sign. */
export function formatNumber(value: number, decimals = 1): string {
  let formatter = formatters.get(decimals);
  if (!formatter) {
    formatter = new Intl.NumberFormat("es-CO", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
    formatters.set(decimals, formatter);
  }
  const text = formatter.format(value).replace("-", "−");
  return /[1-9]/.test(text) ? text : text.replace("−", "");
}

export function formatSigned(value: number, decimals = 1): string {
  const text = formatNumber(value, decimals);
  return value > 0 && /[1-9]/.test(text) ? `+${text}` : text;
}

/** Axis ticks: decimals only when the tick needs them. */
export const formatTick = (value: number) => formatNumber(value, Number.isInteger(value) ? 0 : 1);
