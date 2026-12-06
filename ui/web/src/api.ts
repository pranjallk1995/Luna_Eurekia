/** The backend routes the gateway forwards, and the React Query hooks over them. */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { put, remove, request } from "./http";

export type Kind = "chapter" | "summary";

export type Card = {
  entry_id: string;
  kind: Kind;
  title: string;
  summary: string;
  tags: string[];
  source: string;
  source_url: string;
  /** Its picture in Luna Visia; empty while it has none. */
  image_url: string;
  created_at: string;
  updated_at: string;
};

export type Entry = Card & { content: string };

export type Hit = {
  entry_id: string;
  title: string;
  kind: Kind;
  heading: string;
  passage: string;
  image_url: string;
  updated_at: string;
};

/** How the library is ordered; the backend sorts, since it hands out pages. */
export const SORTS = [
  { id: "similarity", label: "Similarity" },
  { id: "newest", label: "Newest changed" },
  { id: "oldest", label: "Oldest changed" },
  { id: "title", label: "Title, A to Z" },
  { id: "title-desc", label: "Title, Z to A" },
] as const;
export type Sort = (typeof SORTS)[number]["id"];

export type Filters = { kind: Kind | ""; tag: string };

export function queryString(values: Record<string, string | number>): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) if (value !== "") params.set(key, String(value));
  return params.toString();
}

export const useEntries = (filters: Filters, sort: Sort, offset: number, enabled: boolean) =>
  useQuery({
    queryKey: ["entries", filters, sort, offset],
    queryFn: () =>
      request<{ entries: Card[]; total: number }>(`/api/entries?${queryString({ ...filters, sort, offset })}`),
    placeholderData: (previous) => previous,
    enabled,
  });

export const useSearch = (q: string, filters: Filters) =>
  useQuery({
    queryKey: ["search", q, filters],
    queryFn: () =>
      request<{ matched_by: string; results: Hit[] }>(`/api/search?${queryString({ q, ...filters })}`),
    enabled: q !== "",
  });

export const useTags = () =>
  useQuery({
    queryKey: ["tags"],
    queryFn: () => request<{ tags: { tag: string; entries: number }[] }>("/api/tags"),
  });

export const useEntry = (id: string) =>
  useQuery({ queryKey: ["entry", id], queryFn: () => request<Entry>(`/api/entries/${id}`) });

export type Change = Pick<Entry, "title" | "summary" | "content" | "kind" | "tags">;

export function useSave(id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (change: Change) => put<Card>(`/api/entries/${id}`, change),
    onSuccess: () => client.invalidateQueries({ predicate: (query) => query.queryKey[0] !== "session" }),
  });
}

export function useDelete(id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => remove(`/api/entries/${id}`),
    onSuccess: () => {
      // Stale for the next visit, without asking again for what was just deleted.
      void client.invalidateQueries({ queryKey: ["entry", id], refetchType: "none" });
      return client.invalidateQueries({
        predicate: (query) => ["entries", "search", "tags"].includes(String(query.queryKey[0])),
      });
    },
  });
}
