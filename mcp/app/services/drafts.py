"""What an assistant sends to build an entry, and what makes each part complete."""

import math
import re
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Link = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^https?://\S+$", max_length=2000)]
MIN_CONTENT = 500
MIN_ANSWER = 80
# What an entry says when it lists a topic instead of explaining it.
PLACEHOLDER = re.compile(
    r"\b(tbd|todo|to be (explored|determined|added|answered|covered)|topics to (trace|explore|cover)|lorem ipsum"
    r"|(the )?(questions|topics|discussion) (explored|called for|included)|coming soon|\[?insert \w+ here)\b",
    re.IGNORECASE,
)
FENCE = re.compile(r"^\s*(```|~~~)")


Point = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
Points = Annotated[list[Point], Field(min_length=3, max_length=10)]
MIN_POINT = 30


class OutlineSubtopic(BaseModel):
    title: Line
    questions: list[Line] = Field(min_length=1, max_length=8, description="What the reader should be able to answer")


class OutlineChapter(BaseModel):
    title: Line
    subtopics: list[OutlineSubtopic] = Field(min_length=1, max_length=8)


class Answer(BaseModel):
    question: Line = Field(description="Exactly as in the outline")
    answer: str = Field(max_length=20_000, description="The full answer itself, in Markdown")


class Table(BaseModel):
    caption: Line
    columns: list[Line] = Field(min_length=2, max_length=10)
    rows: list[list[str]] = Field(min_length=1, max_length=60)


class Series(BaseModel):
    name: Line
    values: list[float] = Field(min_length=1, max_length=60)


class Chart(BaseModel):
    caption: Line
    type: Literal["bar", "line"]
    labels: list[Line] = Field(min_length=2, max_length=60)
    series: list[Series] = Field(min_length=1, max_length=6)
    unit: str = Field("", max_length=40)
    source_url: Link = Field(description="Where the numbers come from; never invent numbers")


class Step(BaseModel):
    source: Line = Field(description="Who acts")
    target: Line = Field(description="Who receives it")
    label: Line


class Diagram(BaseModel):
    """A sequence of steps between participants."""

    caption: Line
    steps: list[Step] = Field(min_length=2, max_length=30)


class Image(BaseModel):
    url: Link = Field(description="A direct link to a real PNG, JPEG, WebP or GIF file, found by browsing; never guessed")
    alt: Line
    caption: Line
    source_url: Link = Field(description="The page the image is from")


class Reference(BaseModel):
    title: Line
    url: Link = Field(description="A real page, found by browsing or in the conversation; never guessed")


class Subtopic(BaseModel):
    title: Line = Field(description="Exactly as in the outline")
    content: str = Field(max_length=40_000, description="The explanation itself, in Markdown without # headings")
    key_points: Points = Field(description="The crucial takeaways, as statements; never the questions discussed")
    answers: list[Answer]
    tables: list[Table] = Field(default_factory=list, max_length=6)
    charts: list[Chart] = Field(default_factory=list, max_length=6)
    diagrams: list[Diagram] = Field(default_factory=list, max_length=4)
    images: list[Image] = Field(default_factory=list, max_length=4)
    references: list[Reference] = Field(default_factory=list, max_length=20)


class Omitted(BaseModel):
    """Why a chapter has none of something, when it truly cannot."""

    table: str = ""
    chart_or_diagram: str = ""
    image: str = ""


def same(text: str) -> str:
    return " ".join(re.sub(r"\W+", " ", text.casefold()).split())


def duplicates(titles: list[str]) -> bool:
    return len({same(title) for title in titles}) < len(titles)


def point_problems(where: str, points: list[str]) -> list[str]:
    found = []
    for point in points:
        if len(point) < MIN_POINT or point.rstrip("*_ ").endswith("?") or PLACEHOLDER.search(point):
            found.append(f'{where} has "{point[:80]}": state the crucial point itself, in a full sentence.')
    if duplicates(points):
        found.append(f"{where} repeats a point.")
    return found


def outline_problems(chapters: list[OutlineChapter]) -> list[str]:
    found = []
    if duplicates([chapter.title for chapter in chapters]):
        found.append("Two chapters have the same title.")
    for chapter in chapters:
        if duplicates([subtopic.title for subtopic in chapter.subtopics]):
            found.append(f'"{chapter.title}" has two subtopics with the same title.')
        for subtopic in chapter.subtopics:
            if duplicates(subtopic.questions):
                found.append(f'"{subtopic.title}" asks the same question twice.')
    return found


def text_problems(where: str, text: str, least: int) -> list[str]:
    text = text.strip()
    found = []
    if len(text) < least:
        found.append(f"{where} is {len(text)} characters; explain it fully, in at least {least}.")
    if match := PLACEHOLDER.search(text):
        found.append(f'{where} says "{match[0]}": write the substance itself, not that it was asked or is to come.')
    sentences = [part for part in re.split(r"(?<=[.?!])\s+|\n+", text) if part.strip()]
    if sentences and sum(part.rstrip("*_ ").endswith("?") for part in sentences) / len(sentences) > 0.3:
        found.append(f"{where} is mostly questions: answer them.")
    if sum(bool(FENCE.match(line)) for line in text.splitlines()) % 2:
        found.append(f"{where} has a code block that is never closed.")
    return found


def answer_problems(where: str, questions: list[str], given: list[Answer]) -> list[str]:
    answers = {same(answer.question): answer.answer for answer in given}
    found = []
    for question in questions:
        if same(question) not in answers:
            found.append(f'{where} does not answer "{question}".')
        else:
            found += text_problems(f'The answer to "{question}"', answers[same(question)], MIN_ANSWER)
    return found


def chart_problems(chart: Chart) -> list[str]:
    found = []
    if any(len(series.values) != len(chart.labels) for series in chart.series):
        found.append(f'Every series of the chart "{chart.caption}" needs {len(chart.labels)} values.')
    if not all(math.isfinite(value) for series in chart.series for value in series.values):
        found.append(f'The chart "{chart.caption}" has a value that is not a number.')
    return found


def figure_problems(subtopic: Subtopic) -> list[str]:
    """What is wrong with a subtopic's tables, charts and diagrams."""
    found = [
        f'Every row of the table "{table.caption}" needs {len(table.columns)} cells.'
        for table in subtopic.tables if any(len(row) != len(table.columns) for row in table.rows)
    ]
    for chart in subtopic.charts:
        found += chart_problems(chart)
    for diagram in subtopic.diagrams:
        if len({name for step in diagram.steps for name in (step.source, step.target)}) > 8:
            found.append(f'The diagram "{diagram.caption}" has more than 8 participants.')
    return found


def subtopic_problems(plan: OutlineSubtopic, subtopic: Subtopic | None) -> list[str]:
    if subtopic is None:
        return [f'The subtopic "{plan.title}" is missing.']
    where = f'"{plan.title}"'
    found = text_problems(f"The content of {where}", subtopic.content, MIN_CONTENT)
    found += point_problems(f"key_points of {where}", subtopic.key_points)
    found += answer_problems(where, plan.questions, subtopic.answers)
    if not subtopic.references:
        found.append(f"{where} has no reference links.")
    return found + figure_problems(subtopic)


def omission_problems(subtopics: list[Subtopic], omitted: Omitted) -> list[str]:
    """What the chapter has none of, without a reason."""
    present = {
        "table": any(subtopic.tables for subtopic in subtopics),
        "chart_or_diagram": any(subtopic.charts or subtopic.diagrams for subtopic in subtopics),
        "image": any(subtopic.images for subtopic in subtopics),
    }
    return [
        f"The chapter has no {name.replace('_', ' ')}: add one, or say in omitted.{name} why it cannot."
        for name, there in present.items() if not there and len(getattr(omitted, name).strip()) < 20
    ]


def chapter_problems(outline: OutlineChapter, subtopics: list[Subtopic], recap: list[str], omitted: Omitted) -> list[str]:
    """Everything that keeps a chapter from being complete; links and images are checked separately."""
    found = point_problems("The chapter's recap", recap)
    if duplicates([subtopic.title for subtopic in subtopics]):
        found.append("A subtopic is given twice.")
    given = {same(subtopic.title): subtopic for subtopic in subtopics}
    planned = {same(subtopic.title) for subtopic in outline.subtopics}
    found += [f'"{given[key].title}" is not in this chapter\'s outline.' for key in given if key not in planned]
    for plan in outline.subtopics:
        found += subtopic_problems(plan, given.get(same(plan.title)))
    return found + omission_problems(subtopics, omitted)
