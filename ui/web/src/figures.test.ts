import { describe, expect, it } from "vitest";

import { chartGeometry, parseChart, parseDiagram, participants, scale } from "./figures";

const chart = { caption: "c", type: "bar", labels: ["a", "b"], series: [{ name: "s", values: [3, -4] }], unit: "", source_url: "https://a.b" };

describe("figures", () => {
  it("reads good charts and refuses bad ones", () => {
    expect(parseChart(JSON.stringify(chart))?.labels).toEqual(["a", "b"]);
    for (const bad of [{ type: "pie" }, { series: [{ name: "s", values: [1] }] }, { source_url: "javascript:1" }, { labels: null }])
      expect(parseChart(JSON.stringify({ ...chart, ...bad }))).toBeNull();
    expect(parseChart("{")).toBeNull();
  });
  it("scales over every value", () => {
    expect(scale([3, 97], true)).toEqual([0, 50, 100]);
    expect(scale([5, 5], false).length).toBeGreaterThan(1);
    const g = chartGeometry(parseChart(JSON.stringify(chart))!);
    expect(g.y(3)).toBeLessThan(g.zero);
    expect(g.y(-4)).toBeGreaterThan(g.zero);
  });
  it("reads diagrams", () => {
    const d = parseDiagram(JSON.stringify({ caption: "c", steps: [{ source: "App", target: "Bank", label: "pay" }, { source: "Bank", target: "App", label: "ok" }] }));
    expect(participants(d!)).toEqual(["App", "Bank"]);
    expect(parseDiagram('{"caption":"c","steps":[{}]}')).toBeNull();
  });
});
