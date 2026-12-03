/** Reading and laying out the charts and diagrams inside entries. */

export type Chart = { caption: string; type: "bar" | "line"; labels: string[]; series: { name: string; values: number[] }[]; unit: string; source_url: string };
export type Diagram = { caption: string; steps: { source: string; target: string; label: string }[] };

const json = (text: string): any => {
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
};
const isText = (value: unknown): value is string => typeof value === "string";

export function parseChart(text: string): Chart | null {
  const c = json(text);
  const good = c && isText(c.caption) && ["bar", "line"].includes(c.type) && Array.isArray(c.labels) && c.labels.length > 0 && c.labels.every(isText)
    && Array.isArray(c.series) && c.series.length > 0 && c.series.length <= 6
    && c.series.every((s: any) => isText(s?.name) && Array.isArray(s.values) && s.values.length === c.labels.length && s.values.every(Number.isFinite))
    && /^https?:\/\//.test(c.source_url);
  return good ? { ...c, unit: isText(c.unit) ? c.unit : "" } : null;
}

export function parseDiagram(text: string): Diagram | null {
  const d = json(text);
  return d && isText(d.caption) && Array.isArray(d.steps) && d.steps.length > 0
    && d.steps.every((s: any) => isText(s?.source) && isText(s.target) && isText(s.label)) ? d : null;
}

export const participants = (diagram: Diagram): string[] => [...new Set(diagram.steps.flatMap((s) => [s.source, s.target]))];

export const shortNumber = (value: number): string =>
  new Intl.NumberFormat("en", { notation: Math.abs(value) >= 10_000 ? "compact" : "standard", maximumSignificantDigits: 4 }).format(value);

/** Round steps covering the values; bars always start from zero. */
export function scale(values: number[], fromZero: boolean): number[] {
  let low = Math.min(...values, ...(fromZero ? [0] : []));
  let high = Math.max(...values, ...(fromZero ? [0] : []));
  if (low === high) [low, high] = [low - 1, high + 1];
  const rough = (high - low) / 4;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = power * ([1, 2, 5, 10].find((n) => n * power >= rough) ?? 10);
  const first = Math.floor(low / step);
  const last = Math.ceil(high / step);
  return Array.from({ length: last - first + 1 }, (_, i) => Number(((first + i) * step).toPrecision(12)));
}

export function chartGeometry(chart: Chart) {
  const height = 320, left = 70, right = 750, top = 14, bottom = 284;
  const ticks = scale(chart.series.flatMap((s) => s.values), chart.type === "bar");
  const low = ticks[0], high = ticks[ticks.length - 1];
  const y = (value: number) => bottom - ((value - low) / (high - low)) * (bottom - top);
  const band = (right - left) / chart.labels.length;
  return { height, left, right, bottom, ticks, band, y, zero: y(Math.min(Math.max(0, low), high)), x: (i: number) => left + band * (i + 0.5) };
}
