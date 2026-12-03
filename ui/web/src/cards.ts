/** Puts each subtopic of an entry in a collapsible card, as a rehype plugin: the stored Markdown stays plain. */

export type Node = { type: string; tagName?: string; properties?: Record<string, unknown>; children?: Node[]; value?: string };

const level = (node: Node): number => (/^h[1-6]$/.test(node.tagName ?? "") ? Number(node.tagName![1]) : 0);

/** The nodes from each heading of this level up to the next heading of it or above, as cards. */
function wrap(nodes: Node[], at: number): Node[] {
  const out: Node[] = [];
  let body: Node[] | null = null;
  for (const node of nodes) {
    const depth = level(node);
    if (depth && depth <= at) body = null;
    if (depth === at) {
      body = [];
      out.push({
        type: "element", tagName: "details", properties: { className: ["le-card-section"] },
        children: [
          { type: "element", tagName: "summary", properties: {}, children: [node] },
          { type: "element", tagName: "div", properties: { className: ["le-card-body"] }, children: body },
        ],
      });
    } else (body ?? out).push(node);
  }
  return out;
}

/** Cards for a chapter's ### subtopics; a chapter without any becomes one card itself. */
export function cards(nodes: Node[]): Node[] {
  const out: Node[] = [];
  let chapter: Node[] = [];
  const close = () => {
    out.push(...wrap(chapter, chapter.some((node) => level(node) === 3) ? 3 : 2));
    chapter = [];
  };
  for (const node of nodes) {
    if (level(node) === 1 || level(node) === 2) close();
    chapter.push(node);
  }
  close();
  return out;
}

const textOf = (node: Node): string => node.value ?? (node.children ?? []).map(textOf).join("");
const isBlank = (node: Node) => node.type === "text" && !node.value?.trim();

function style(node: Node, name: string): void {
  node.properties = { ...node.properties, className: [name] };
}

/** Marks the parts of a subtopic that read differently: its key points, its questions and its sources. */
export function mark(nodes: Node[]): void {
  let section = "";
  for (const node of nodes) {
    if (level(node)) section = textOf(node).trim();
    else if (node.tagName === "ul" && (section === "Key points" || section === "Recap")) style(node, "le-points");
    else if (node.tagName === "p") {
      const inside = (node.children ?? []).filter((child) => !isBlank(child));
      if (section === "Questions and answers" && inside.length === 1 && inside[0].tagName === "strong") style(node, "le-question");
      else if (/^Sources: \[\d/.test(textOf(node))) style(node, "le-sources");
    }
  }
}

export const rehypeCards = () => (tree: Node) => {
  mark(tree.children ?? []);
  tree.children = cards(tree.children ?? []);
};
