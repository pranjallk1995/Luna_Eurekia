/** Small pure helpers for showing entries. */

import type { Kind } from "./api";

export const KIND_NAMES: Record<Kind, string> = { chapter: "Chapter", summary: "Summary" };

export const shortDate = (value: string): string =>
  new Date(value.replace(" ", "T").replace(/([+-]\d\d)$/, "$1:00")).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });

/** About 220 words a minute. */
export const readingMinutes = (text: string): number =>
  Math.max(1, Math.round(text.trim().split(/\s+/).length / 220));

export const parseTags = (text: string): string[] =>
  [...new Set(text.split(",").map((tag) => tag.trim().toLowerCase()).filter(Boolean))];

/** The entry a link points at, such as "#/entry/<id>". */
export const entryInHash = (hash: string): string => /^#\/entry\/([0-9a-f-]{36})$/.exec(hash)?.[1] ?? "";
