import { AArrowDown, AArrowUp, ArrowLeft, ChevronsDownUp, ChevronsUpDown, ExternalLink, Pencil, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";

import { useDelete, useEntry, useSave, type Entry, type Kind } from "../api";
import { KIND_NAMES, parseTags, readingMinutes, shortDate } from "../format";
import { rehypeCards } from "../cards";
import { messageOf, remember, remembered } from "../lib";
import { ConfirmDialog } from "./ConfirmDialog";
import { DrawPicture } from "./DrawPicture";
import { Tags } from "./Tags";
import { Figure } from "./Figures";
import { useToast } from "./Toasts";

function Editor({ entry, onDone }: { entry: Entry; onDone: () => void }) {
  const [draft, setDraft] = useState({ ...entry, tags: entry.tags.join(", ") });
  const save = useSave(entry.entry_id);
  const toast = useToast();
  const submit = () =>
    save.mutate(
      { title: draft.title, summary: draft.summary, content: draft.content, kind: draft.kind, tags: parseTags(draft.tags) },
      { onSuccess: () => { toast("Saved"); onDone(); } },
    );

  return (
    <form className="lv-form le-panel" onSubmit={(event) => { event.preventDefault(); submit(); }}>
      <label className="lv-field">Title<input className="lv-input" required value={draft.title} onChange={(event) => setDraft({ ...draft, title: event.target.value })} /></label>
      <label className="lv-field">Kind
        <select className="lv-select" value={draft.kind} onChange={(event) => setDraft({ ...draft, kind: event.target.value as Kind })}>
          <option value="chapter">Chapter</option>
          <option value="summary">Summary</option>
        </select>
      </label>
      <label className="lv-field">Topics, separated by commas<input className="lv-input" value={draft.tags} onChange={(event) => setDraft({ ...draft, tags: event.target.value })} /></label>
      <label className="lv-field">In short<textarea className="lv-input" rows={3} value={draft.summary} onChange={(event) => setDraft({ ...draft, summary: event.target.value })} /></label>
      <label className="lv-field">Text (Markdown)<textarea className="lv-input" rows={24} required value={draft.content} onChange={(event) => setDraft({ ...draft, content: event.target.value })} /></label>
      {save.error && <p className="lv-alert lv-alert-error">{messageOf(save.error, "That could not be saved.")}</p>}
      <div className="lv-confirm-actions">
        <button className="lv-button" type="button" onClick={onDone}>Cancel</button>
        <button className="lv-button lv-button-primary" type="submit" disabled={save.isPending}>Save</button>
      </div>
    </form>
  );
}

const SIZES = ["small", "medium", "large", "larger"] as const;
const SIZE_KEY = "eurekia-text-size";

/** One entry, set for long reading. */
export function Reader({ id }: { id: string }) {
  const { data: entry, error } = useEntry(id);
  const erase = useDelete(id);
  const [editing, setEditing] = useState(false);
  const [size, setSize] = useState(() => remembered<(typeof SIZES)[number]>(SIZE_KEY, SIZES, "medium"));
  const at = SIZES.indexOf(size);
  const resize = (step: number) => {
    const next = SIZES[at + step];
    remember(SIZE_KEY, next);
    setSize(next);
  };
  const article = useRef<HTMLElement>(null);
  const openAll = (open: boolean) => article.current?.querySelectorAll("details").forEach((card) => { card.open = open; });
  const [deleting, setDeleting] = useState(false);
  useEffect(() => {
    // Braces: newer browsers return a promise from scrollTo, which React would call as a cleanup.
    window.scrollTo(0, 0);
  }, [id]);

  return (
    <>
      <div className="le-bar le-reading">
        <a className="lv-button" href="#/"><ArrowLeft size={16} />Back</a>
        {entry && !editing && (
          <span>
            <button className="lv-icon-button" type="button" aria-label="Smaller text" title="Smaller text" disabled={at === 0} onClick={() => resize(-1)}><AArrowDown size={18} /></button>
            <button className="lv-icon-button" type="button" aria-label="Larger text" title="Larger text" disabled={at === SIZES.length - 1} onClick={() => resize(1)}><AArrowUp size={18} /></button>
            <button className="lv-icon-button" type="button" aria-label="Expand all" title="Expand all" onClick={() => openAll(true)}><ChevronsUpDown size={17} /></button>
            <button className="lv-icon-button" type="button" aria-label="Collapse all" title="Collapse all" onClick={() => openAll(false)}><ChevronsDownUp size={17} /></button>
            <DrawPicture entryId={entry.entry_id} title={entry.title} hasPicture={Boolean(entry.image_url)} />
            <button className="lv-icon-button" type="button" aria-label="Edit" onClick={() => setEditing(true)}><Pencil size={17} /></button>
            <button className="lv-icon-button" type="button" aria-label="Delete" onClick={() => setDeleting(true)}><Trash2 size={17} /></button>
          </span>
        )}
      </div>
      {error && <p className="lv-alert lv-alert-error">{messageOf(error, "This entry could not be opened.")}</p>}
      {entry && editing && <Editor entry={entry} onDone={() => setEditing(false)} />}
      {entry && !editing && (
        <article className={`le-article le-text-${size}`} ref={article}>
          {entry.image_url && <img className="le-hero" src={entry.image_url} alt="" />}
          <h1>{entry.title}</h1>
          <p className="le-meta">
            {[KIND_NAMES[entry.kind], shortDate(entry.created_at), `${readingMinutes(entry.content)} min read`].join(" · ")}
          </p>
          <Tags tags={entry.tags} />
          {entry.summary && <p className="le-lead">{entry.summary}</p>}
          <Markdown
            remarkPlugins={[remarkGfm]}
            rehypePlugins={[rehypeCards]}
            components={{
              a: ({ href, children }) => <a href={href} target="_blank" rel="noreferrer noopener">{children}</a>,
              // Only pictures Eurekia keeps: never load one from wherever a conversation's text points.
              img: ({ alt, src }) => typeof src === "string" && /^\/api\/images\/[0-9a-f-]{36}$/.test(src) ? <img src={src} alt={alt} loading="lazy" /> : <a href={typeof src === "string" ? src : undefined} target="_blank" rel="noreferrer noopener">{alt || "Picture"}</a>,
              pre: ({ node, children }) => {
                const code = node?.children[0];
                if (code?.type === "element" && code.children[0]?.type === "text") {
                  const language = String((code.properties.className as string[] | undefined)?.[0] ?? "");
                  if (language === "language-chart") return <Figure kind="chart" text={code.children[0].value} />;
                  if (language === "language-diagram") return <Figure kind="diagram" text={code.children[0].value} />;
                }
                return <pre>{children}</pre>;
              },
              // A wide table scrolls inside itself, not the page.
              table: ({ children }) => <div className="le-table"><table>{children}</table></div>,
            }}
          >
            {entry.content}
          </Markdown>
          {(entry.source || entry.source_url) && (
            <p className="le-meta le-source">
              From {entry.source_url ? (
                <a href={entry.source_url} target="_blank" rel="noreferrer noopener">{entry.source || "the conversation"} <ExternalLink size={12} /></a>
              ) : entry.source}
            </p>
          )}
        </article>
      )}
      {entry && deleting && (
        <ConfirmDialog
          title="Delete entry"
          message="Delete this for good?"
          subject={entry.title}
          action="Delete"
          icon={Trash2}
          run={async () => { await erase.mutateAsync(); location.hash = "#/"; }}
          onClose={() => setDeleting(false)}
        />
      )}
    </>
  );
}
