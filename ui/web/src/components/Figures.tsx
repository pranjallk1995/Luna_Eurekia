import { chartGeometry, parseChart, parseDiagram, participants, shortNumber, type Chart, type Diagram } from "../figures";

const COLORS = ["#3987e5", "#d95926", "#4ade80", "#c084fc", "#fbbf24", "#fb7185"];
const WIDTH = 760;

function ChartFigure({ chart }: { chart: Chart }) {
  const { x, y, zero, ticks, height, left, right, bottom, band } = chartGeometry(chart);
  const every = Math.ceil(chart.labels.length / 8);
  const bar = Math.min((band * 0.7) / chart.series.length, 48);
  const value = (n: number) => `${shortNumber(n)}${chart.unit ? ` ${chart.unit}` : ""}`;
  const text = chart.series.map((s) => `${s.name}: ${s.values.map((v, i) => `${chart.labels[i]} ${value(v)}`).join(", ")}`).join("; ");

  return (
    <figure className="le-figure">
      <figcaption>{chart.caption}{chart.unit && ` (${chart.unit})`}</figcaption>
      <div className="le-table">
        <svg viewBox={`0 0 ${WIDTH} ${height}`} role="img" aria-label={`${chart.caption}. ${text}`}>
          {ticks.map((tick) => (
            <g key={tick}>
              <line className="le-axis" x1={left} x2={right} y1={y(tick)} y2={y(tick)} />
              <text x={left - 8} y={y(tick) + 4} textAnchor="end">{shortNumber(tick)}</text>
            </g>
          ))}
          {chart.labels.map((label, i) => i % every === 0 && (
            <text key={i} x={x(i)} y={bottom + 18} textAnchor="middle">{label.length > 13 ? `${label.slice(0, 12)}…` : label}<title>{label}</title></text>
          ))}
          {chart.series.map((series, s) => (
            <g key={s}>
              {chart.type === "line" && (
                <polyline fill="none" stroke={COLORS[s]} strokeWidth={2} points={series.values.map((v, i) => `${x(i)},${y(v)}`).join(" ")} />
              )}
              {series.values.map((v, i) => chart.type === "line" ? (
                <circle key={i} cx={x(i)} cy={y(v)} r={4} fill={COLORS[s]}><title>{`${series.name}, ${chart.labels[i]}: ${value(v)}`}</title></circle>
              ) : (
                <rect key={i} x={x(i) + (s - chart.series.length / 2) * bar + 1} width={Math.max(bar - 2, 1)} y={Math.min(y(v), zero)} height={Math.max(Math.abs(zero - y(v)), 1)} rx={2} fill={COLORS[s]}>
                  <title>{`${series.name}, ${chart.labels[i]}: ${value(v)}`}</title>
                </rect>
              ))}
            </g>
          ))}
        </svg>
      </div>
      {chart.series.length > 1 && (
        <p className="le-legend">{chart.series.map((s, i) => <span key={i}><i style={{ background: COLORS[i] }} />{s.name}</span>)}</p>
      )}
      <p className="le-meta"><a href={chart.source_url} target="_blank" rel="noreferrer noopener">Source of the numbers</a></p>
    </figure>
  );
}

/** Who sends what to whom, top to bottom. */
function DiagramFigure({ diagram }: { diagram: Diagram }) {
  const names = participants(diagram);
  const column = Math.max(170, WIDTH / names.length);
  const width = column * names.length;
  const at = (name: string) => names.indexOf(name) * column + column / 2;
  const height = 64 + diagram.steps.length * 46;
  const clip = (text: string, most: number) => (text.length > most ? `${text.slice(0, most - 1)}…` : text);

  return (
    <figure className="le-figure">
      <figcaption>{diagram.caption}</figcaption>
      <div className="le-table">
        <svg viewBox={`0 0 ${width} ${height}`} style={{ minWidth: width * 0.75 }} role="img" aria-label={diagram.caption}>
          {names.map((name) => (
            <g key={name}>
              <line className="le-axis" x1={at(name)} x2={at(name)} y1={40} y2={height} />
              <rect className="le-actor" x={at(name) - column / 2 + 8} y={4} width={column - 16} height={34} rx={8} />
              <text className="le-strong" x={at(name)} y={26} textAnchor="middle">{clip(name, Math.floor((column - 28) / 7.5))}<title>{name}</title></text>
            </g>
          ))}
          {diagram.steps.map((step, i) => {
            const from = at(step.source), to = at(step.target), y = 84 + i * 46, way = to >= from ? 1 : -1;
            return (
              <g key={i} className="le-step">
                <title>{`${i + 1}. ${step.source} to ${step.target}: ${step.label}`}</title>
                <circle cx={from} cy={y} r={10} />
                <text className="le-strong" x={from} y={y + 4} textAnchor="middle">{i + 1}</text>
                {from !== to && <path d={`M${from + way * 10} ${y}H${to}M${to - way * 8} ${y - 5}L${to} ${y}L${to - way * 8} ${y + 5}`} />}
              </g>
            );
          })}
        </svg>
      </div>
      <ol className="le-steps">
        {diagram.steps.map((step, i) => <li key={i}><strong>{step.source === step.target ? step.source : `${step.source} → ${step.target}`}</strong>: {step.label}</li>)}
      </ol>
    </figure>
  );
}

/** A chart or diagram block; anything malformed stays visible as text. */
export function Figure({ kind, text }: { kind: "chart" | "diagram"; text: string }) {
  const chart = kind === "chart" ? parseChart(text) : null;
  const diagram = kind === "diagram" ? parseDiagram(text) : null;
  if (chart) return <ChartFigure chart={chart} />;
  if (diagram) return <DiagramFigure diagram={diagram} />;
  return <pre><code>{text}</code></pre>;
}
