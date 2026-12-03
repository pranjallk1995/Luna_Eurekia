import { describe, expect, it } from "vitest";

import { cards, mark, type Node } from "./cards";

const el = (tagName: string): Node => ({ type: "element", tagName, children: [] });
const shape = (nodes: Node[]): unknown[] =>
  nodes.map((n) => (n.tagName === "details" ? [n.children![0].children![0].tagName, ...shape(n.children![1].children!)] : n.tagName));

describe("cards", () => {
  it("wraps each subtopic and keeps chapter headings outside", () => {
    expect(shape(cards(["p", "h2", "p", "h3", "p", "h4", "p", "h3", "h2", "h3", "ul"].map(el)))).toEqual(
      ["p", "h2", "p", ["h3", "p", "h4", "p"], ["h3"], "h2", ["h3", "ul"]]);
  });
  it("makes a chapter without subtopics one card", () => {
    expect(shape(cards(["h1", "p", "h2", "p", "h2", "ol"].map(el)))).toEqual(["h1", "p", ["h2", "p"], ["h2", "ol"]]);
  });
  it("marks key points, questions and sources only where they belong", () => {
    const text = (tagName: string, value: string): Node => ({ type: "element", tagName, children: [{ type: "text", value }] });
    const strong = (value: string): Node => ({ type: "element", tagName: "p", children: [text("strong", value)] });
    const nodes = [strong("Table caption"), el("ul"), text("h4", "Key points"), el("ul"), text("h4", "Questions and answers"), strong("Why?"), text("p", "Because."), text("p", "Sources: [1]")];
    mark(nodes);
    expect(nodes.map((n) => (n.properties?.className as string[] | undefined)?.[0])).toEqual(
      [undefined, undefined, undefined, "le-points", undefined, "le-question", undefined, "le-sources"]);
  });
  it("leaves an entry without headings alone", () => {
    expect(shape(cards(["p", "ul"].map(el)))).toEqual(["p", "ul"]);
  });
});
