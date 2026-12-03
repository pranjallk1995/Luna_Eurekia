"""The LangGraph workflow that asks an assistant for an entry part by part.

Each MCP call runs the graph once over the saved draft: check what was sent, keep it if it is complete, then say
what to send next. A draft is a plain row, so it survives restarts and belongs to one person.

    outline -> accept -> chapter 1 -> accept -> ... -> assemble
       ^         |           ^          |
       +-- problems          +-- problems
"""

from typing import Any, Protocol, TypedDict

from langgraph.graph import END, START, StateGraph

from app.services import rendering
from app.services.drafts import (
    MIN_ANSWER, MIN_CONTENT, Omitted, OutlineChapter, Subtopic, chapter_problems, outline_problems,
)


class Web(Protocol):
    def dead_links(self, urls: list[str]) -> list[str]: ...

    def images(self, urls: list[str]) -> tuple[dict[str, tuple[str, bytes]], list[str]]: ...


class State(TypedDict, total=False):
    title: str
    outline: list[dict[str, Any]]
    chapters: list[dict[str, Any]]  # Each {"subtopics", "recap"}.
    images: dict[str, str]  # An image's link, and the id it is kept under.
    submission: dict[str, Any] | None
    problems: list[str]
    fetched: dict[str, tuple[str, bytes]]
    request: dict[str, Any]
    complete: bool


def planned(state: State) -> list[OutlineChapter]:
    return [OutlineChapter.model_validate(chapter) for chapter in state.get("outline") or []]


class EntryWorkflow:
    def __init__(self, web: Web) -> None:
        self.web = web
        graph = StateGraph(State)
        graph.add_node("check_outline", self.check_outline)
        graph.add_node("check_chapter", self.check_chapter)
        graph.add_node("check_web", self.check_web)
        graph.add_node("accept", self.accept)
        graph.add_node("ask", self.ask)
        graph.add_conditional_edges(START, self.entry_point, ["check_outline", "check_chapter", "ask"])
        graph.add_conditional_edges("check_outline", lambda s: "ask" if s["problems"] else "accept", ["ask", "accept"])
        graph.add_conditional_edges("check_chapter", lambda s: "ask" if s["problems"] else "check_web", ["ask", "check_web"])
        graph.add_conditional_edges("check_web", lambda s: "ask" if s["problems"] else "accept", ["ask", "accept"])
        graph.add_conditional_edges("accept", lambda s: END if s["complete"] else "ask", ["ask", END])
        graph.add_edge("ask", END)
        self.graph = graph.compile()

    def run(self, draft: State, submission: dict[str, Any] | None = None) -> State:
        return self.graph.invoke({
            **draft, "submission": submission, "problems": [], "fetched": {}, "request": {}, "complete": False})

    @staticmethod
    def entry_point(state: State) -> str:
        if not state["submission"]:
            return "ask"
        return "check_chapter" if state.get("outline") else "check_outline"

    @staticmethod
    def check_outline(state: State) -> State:
        if "outline" not in state["submission"]:
            return {"problems": ["Send the outline first, with submit_outline."]}
        chapters = [OutlineChapter.model_validate(chapter) for chapter in state["submission"]["outline"]]
        return {"problems": outline_problems(chapters)}

    @staticmethod
    def check_chapter(state: State) -> State:
        sent, outline, done = state["submission"], planned(state), len(state.get("chapters") or [])
        if "outline" in sent:
            return {"problems": ["The outline is already accepted; send the next chapter with submit_chapter."]}
        if sent["number"] != done + 1:
            return {"problems": [f"Chapter {done + 1} is next, not {sent['number']}."]}
        subtopics = [Subtopic.model_validate(subtopic) for subtopic in sent["subtopics"]]
        return {"problems": chapter_problems(outline[done], subtopics, sent["recap"], Omitted.model_validate(sent["omitted"]))}

    def check_web(self, state: State) -> State:
        """References must exist and images must load; a guessed link is sent back."""
        subtopics = [Subtopic.model_validate(subtopic) for subtopic in state["submission"]["subtopics"]]
        links = [ref.url for subtopic in subtopics for ref in subtopic.references]
        links += [chart.source_url for subtopic in subtopics for chart in subtopic.charts]
        links += [image.source_url for subtopic in subtopics for image in subtopic.images]
        wanted = [image.url for subtopic in subtopics for image in subtopic.images]
        wanted = [url for url in dict.fromkeys(wanted) if url not in (state.get("images") or {})]
        problems = [f"{url} does not exist: give a real page." for url in self.web.dead_links(list(dict.fromkeys(links)))]
        fetched, failed = self.web.images(wanted)
        problems += [f"{problem}. Give another, or leave images out and explain in omitted.image." for problem in failed]
        return {"problems": problems, "fetched": {} if problems else fetched}

    @staticmethod
    def accept(state: State) -> State:
        sent = state["submission"]
        if "outline" in sent:
            return {"outline": sent["outline"], "chapters": [], "complete": False}
        chapters = [*(state.get("chapters") or []), {"subtopics": sent["subtopics"], "recap": sent["recap"]}]
        return {"chapters": chapters, "complete": len(chapters) == len(state["outline"])}

    @staticmethod
    def ask(state: State) -> State:
        """What to send next."""
        outline, done = planned(state), len(state.get("chapters") or [])
        if not outline:
            return {"request": {
                "call": "submit_outline",
                "what": "Plan the whole entry: chapters, each chapter's subtopics, and each subtopic's questions. Cover "
                        "everything the user asked in the conversation, answered there or not.",
            }}
        chapter = outline[done]
        return {"request": {
            "call": "submit_chapter", "number": done + 1, "of": len(outline), "chapter": chapter.model_dump(),
            "what": "Write this chapter in full, every subtopic at once. Where the conversation left a question open, "
                    "research it (browse the web) and answer it; say so where sources disagree or nobody knows.",
            "each_subtopic_needs": [
                f"content: the explanation itself, at least {MIN_CONTENT} characters, with reasoning and examples",
                "key_points: 3-10 crucial takeaways as full statements, not the questions discussed",
                f"answers: a full answer, at least {MIN_ANSWER} characters, to every question above, worded exactly the same",
                "references: real links to what it rests on",
            ],
            "the_chapter_needs": [
                "recap: 3-10 statements summing up the whole chapter's crucial points",
                "at least one table", "at least one chart (real numbers, with source_url) or step diagram",
                "at least one image (a direct link to the file)",
                "for any of those that truly does not fit, the reason in omitted",
            ],
        }}

    @staticmethod
    def assemble(state: State) -> str:
        chapters = [
            ([Subtopic.model_validate(subtopic) for subtopic in chapter["subtopics"]], chapter["recap"])
            for chapter in state["chapters"]
        ]
        return rendering.entry(planned(state), chapters, state.get("images") or {})
