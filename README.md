# Luna Eurekia

**Private AI-managed knowledge library.** Say "store this convo as a chapter" (or a summary) to Claude, ChatGPT or any
assistant connected to Eurekia. It writes the entry; Eurekia keeps it, embeds it on your own machine, and lets you
read it or find anything in it, in the app or from the next chat.

<p align="center">
  <a href="docs/assets/luna-eurekia-showcase.mp4"><img src="docs/assets/luna-eurekia-showcase.webp" alt="Searching Luna Eurekia by meaning, then reading a chapter with collapsible cards, a diagram, a table and a chart" width="900"></a>
</p>

<p align="center"><em>Finding a chapter by meaning, then reading it card by card. Select it for the sharper video.</em></p>

- **Chapters** keep the explanations and nuance; **summaries** keep the key points. Both are Markdown.
- **Search by meaning and by words**, ranked together. If the embedding model is busy, words still work.
- **Add to an entry** in a later conversation, edit it on the page, or delete it.
- **Private:** runs on [Luna Sentia](https://github.com/pranjallk1995/Luna_Sentia), each person in their own space.

## Run

`./Luna_Sentia/luna.sh start --build eurekia`, then open <http://localhost:18508>. Connect an assistant to
`<MCP address>/mcp` (port 18008) and sign in. Settings are in `.env.example`.

| MCP tool | What it does |
| --- | --- |
| `start_entry`, `submit_outline`, `submit_chapter` | Build a complete chapter entry, part by part |
| `draft_status` | Resume an unfinished entry |
| `store_summary` | Keep the key points only |
| `search` | Find passages by meaning and words |
| `read_entry`, `list_entries` | Read one, or browse |
| `update_entry` | Append to, edit or retag an entry |
| `delete_entry` | Delete one for good |

## How it works

A chapter entry is built by a LangGraph workflow (`mcp/app/services/workflow.py`). It asks the assistant for an outline
(chapters, subtopics, questions), then for each chapter in full: explanations, key points and a recap, an answer to
every question, tables, charts or step diagrams, images, and reference links. Lists of questions, missing parts and
links that do not exist are sent back. Images are downloaded and kept with the entry; nothing is stored until it is
complete. Drafts last 30 days.

An entry is split at its Markdown headings into passages of up to 1,200 characters, each keeping its heading path.
They can be found by words at once; a background worker embeds them with `qwen3-embedding:0.6b` through Sentia and
retries if the model is away. Search ranks by cosine similarity (pgvector) and full text, fused with Reciprocal Rank
Fusion.

## The Luna apps

![Luna ecosystem architecture](docs/luna-ecosystem.svg)

Eurekia runs on [Luna Sentia](https://github.com/pranjallk1995/Luna_Sentia), which provides its database, sign-in,
proxy and embedding model.

## Documentation

The [wiki](https://github.com/pranjallk1995/Luna_Eurekia/wiki): [Getting started](https://github.com/pranjallk1995/Luna_Eurekia/wiki/Getting-Started), [Architecture](https://github.com/pranjallk1995/Luna_Eurekia/wiki/Architecture) and
[MCP tools](https://github.com/pranjallk1995/Luna_Eurekia/wiki/MCP-Tools).

## Tests

`mcp`: `python -m unittest discover tests` (set `EUREKIA_TEST_DATABASE_URL` to a throwaway pgvector database for the
integration tests). `ui`: `python -m unittest discover tests`. `ui/web`: `npm test`.
