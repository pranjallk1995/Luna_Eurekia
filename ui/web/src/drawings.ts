/** An entry's picture drawn in the background by Luna Sentia's image model: one to four minutes, followed by polling. */

import { post, request } from "./http";

export const DRAWING_POLL_MS = 4000;

export type DrawingAvailability = { available: boolean; reason: string };
export type Drawing = { id: string; subject: string; status: string; error: string; seconds: number };

export const drawings = {
  availability: () => request<DrawingAvailability>("/api/drawings"),
  start: (entryId: string, details: string) => post<Drawing>(`/api/entries/${entryId}/drawing`, { details }),
  get: (id: string) => request<Drawing>(`/api/drawings/${id}`),
};

const STAGES: Record<string, string> = {
  queued: "waiting for the image model",
  reading: "reading the description",
  drawing: "drawing",
  storing: "storing it in Luna Visia",
};

/** What the drawing is doing now, for the button's title and the person. */
export function drawingStage(status: string): string {
  return STAGES[status] ?? "working";
}

/** Whether polling can stop. */
export function drawingFinished(status: string): boolean {
  return status === "done" || status === "failed";
}
