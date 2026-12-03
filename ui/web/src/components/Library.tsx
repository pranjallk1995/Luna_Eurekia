import { Search } from "lucide-react";
import { useEffect, useState } from "react";

import { useEntries, useSearch, useTags, type Kind } from "../api";
import { KIND_NAMES, shortDate } from "../format";
import { messageOf } from "../lib";
import { Pager } from "./Pager";
import { Tags } from "./Tags";

const PAGE = 20;
const TYPING_MS = 350;

export type LibraryState = { text: string; tag: string; page: number };
export const emptyLibrary: LibraryState = { text: "", tag: "", page: 0 };

type Props = { kind: Kind | ""; state: LibraryState; onChange: (state: LibraryState) => void };

/** Search, and everything stored. */
export function Library({ kind, state, onChange }: Props) {
  const { text, tag, page } = state;
  const filters = { kind, tag };
  const [query, setQuery] = useState(text.trim());
  useEffect(() => {
    const timer = setTimeout(() => setQuery(text.trim()), TYPING_MS);
    return () => clearTimeout(timer);
  }, [text]);

  const tags = useTags();
  const found = useSearch(query, filters);
  const list = useEntries(filters, page * PAGE, query === "");
  const error = query ? found.error : list.error;
  const total = list.data?.total ?? 0;

  return (
    <>
      <div className="le-tools">
        <div className="le-search">
          <Search size={17} aria-hidden="true" />
          <input
            className="lv-input"
            type="search"
            aria-label="Search"
            placeholder="What did I learn about…"
            value={text}
            onChange={(event) => onChange({ ...state, text: event.target.value })}
          />
        </div>
        <select className="lv-select" aria-label="Topic" value={tag} onChange={(event) => onChange({ ...state, tag: event.target.value, page: 0 })}>
          <option value="">Every topic</option>
          {tags.data?.tags.map(({ tag: name, entries }) => (
            <option key={name} value={name}>{`${name} (${entries})`}</option>
          ))}
        </select>
      </div>

      {error && <p className="lv-alert lv-alert-error">{messageOf(error, "Luna Eurekia could not be reached.")}</p>}
      {query ? (
        <>
          {found.isLoading && <p className="lv-caption le-count">Searching…</p>}
          {found.data?.matched_by.startsWith("words") && (
            <p className="lv-alert">The embedding model is busy, so these match your words only.</p>
          )}
          {found.data?.results.length === 0 && <p className="lv-alert">Nothing stored matches that.</p>}
          <ul className="le-grid">
            {found.data?.results.map((hit, index) => (
              <li key={`${hit.entry_id}-${index}`}>
                <a className="le-card" href={`#/entry/${hit.entry_id}`}>
                  <h2>{hit.title}</h2>
                  {hit.heading && <p className="le-meta">{hit.heading}</p>}
                  <p className="le-excerpt">{hit.passage}</p>
                  <p className="le-meta le-foot">{KIND_NAMES[hit.kind]} · {shortDate(hit.updated_at)}</p>
                </a>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <>
          {list.data && total > 0 && <p className="lv-caption le-count">{total === 1 ? "1 entry" : `${total} entries`}</p>}
          {list.data && total === 0 && (
            <p className="lv-alert">
              {kind || tag
                ? "Nothing stored matches these filters."
                : "Nothing stored yet. In a chat connected to Eurekia, say “store this convo as a chapter”."}
            </p>
          )}
          <ul className="le-grid">
            {list.data?.entries.map((entry) => (
              <li key={entry.entry_id}>
                <a className="le-card" href={`#/entry/${entry.entry_id}`}>
                  <h2>{entry.title}</h2>
                  {entry.summary && <p className="le-excerpt">{entry.summary}</p>}
                  <Tags tags={entry.tags} limit={3} />
                  <p className="le-meta le-foot">{KIND_NAMES[entry.kind]} · {shortDate(entry.updated_at)}</p>
                </a>
              </li>
            ))}
          </ul>
          <Pager page={page} count={Math.ceil(total / PAGE)} onChange={(next) => onChange({ ...state, page: next })} />
        </>
      )}
    </>
  );
}
