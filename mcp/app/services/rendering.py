"""A finished draft as one Markdown entry."""

import json
import re

from app.services.drafts import FENCE, OutlineChapter, Subtopic, same

HEADING = re.compile(r"^#{1,6}\s+")


def cell(text: str) -> str:
    return " ".join(text.split()).replace("\\", "\\\\").replace("|", "\\|")


def label(text: str) -> str:
    return re.sub(r"([\[\]\\])", r"\\\1", " ".join(text.split()))


def link(url: str) -> str:
    return url.replace("(", "%28").replace(")", "%29").replace("<", "%3C").replace(">", "%3E")


def body(text: str) -> str:
    """The text with any headings of its own below the entry's."""
    lines, fenced = [], False
    for line in text.strip().splitlines():
        if FENCE.match(line):
            fenced = not fenced
        lines.append(line if fenced else HEADING.sub("##### ", line))
    return "\n".join(lines)


def bullets(points: list[str]) -> str:
    return "\n".join(f"- {' '.join(point.split())}" for point in points)


def block(language: str, value: dict) -> str:
    return f"```{language}\n{json.dumps(value, ensure_ascii=False)}\n```"


def entry(outline: list[OutlineChapter], chapters: list[tuple[list[Subtopic], list[str]]], images: dict[str, str]) -> str:
    numbers: dict[str, int] = {}
    titles: dict[str, str] = {}

    def cite(url: str, title: str) -> str:
        titles.setdefault(url, title)
        number = numbers.setdefault(url, len(numbers) + 1)
        return f"[\\[{number}\\]]({link(url)})"

    parts: list[str] = []
    for plan, (subtopics, recap) in zip(outline, chapters):
        parts.append(f"## {cell(plan.title)}")
        given = {same(subtopic.title): subtopic for subtopic in subtopics}
        for planned in plan.subtopics:
            subtopic = given[same(planned.title)]
            parts += [f"### {cell(planned.title)}", body(subtopic.content)]
            for table in subtopic.tables:
                rows = [table.columns, ["---"] * len(table.columns), *table.rows]
                parts += [f"**{cell(table.caption)}**", "\n".join(f"| {' | '.join(map(cell, row))} |" for row in rows)]
            for chart in subtopic.charts:
                cite(chart.source_url, chart.caption)
                parts.append(block("chart", chart.model_dump()))
            parts += [block("diagram", diagram.model_dump()) for diagram in subtopic.diagrams]
            for image in subtopic.images:
                parts += [f"![{label(image.alt)}](/api/images/{images[image.url]})",
                          f"*{label(image.caption)}* ([source]({link(image.source_url)}))"]
            parts += ["#### Key points", bullets(subtopic.key_points)]
            parts.append("#### Questions and answers")
            answers = {same(answer.question): answer.answer for answer in subtopic.answers}
            for question in planned.questions:
                parts += [f"**{cell(question)}**", body(answers[same(question)])]
            parts.append("Sources: " + " ".join(cite(ref.url, ref.title) for ref in subtopic.references))
        parts += ["### Recap", bullets(recap)]
    parts.append("## References")
    parts.append("\n".join(f"{number}. [{label(titles[url])}]({link(url)})" for url, number in numbers.items()))
    return "\n\n".join(parts)
