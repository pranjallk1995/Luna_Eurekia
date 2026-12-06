"""Split an entry's Markdown into passages that keep their headings."""

import re
from collections.abc import Iterator

HEADING = re.compile(r"^(#{1,6})\s+(\S.*)$")
FENCE = re.compile(r"^\s*(```|~~~)")


def heading(line: str) -> tuple[int, str] | None:
    """A heading line's level and title, without the #s that may close it."""
    match = HEADING.match(line)
    if not match:
        return None
    title = match[2].rstrip()
    if title == match[2]:
        title = title.rstrip("#").rstrip() or title
    return len(match[1]), title


def marked(markdown: str) -> Iterator[tuple[str, tuple[int, str] | None]]:
    """Each line, with its heading if it is one; a # inside a code block is not."""
    fence = ""
    for line in markdown.splitlines():
        mark = FENCE.match(line)
        if mark:
            fence = "" if fence == mark[1] else fence or mark[1]
        yield line, None if fence or mark else heading(line)


def sections(markdown: str) -> list[tuple[str, str]]:
    """Each section's heading path ("Payments > UPI") and text."""
    found: list[tuple[str, str]] = []
    path: list[tuple[int, str]] = []
    lines: list[str] = []

    def close() -> None:
        text = "\n".join(lines).strip()
        if text:
            found.append((" > ".join(title for _, title in path), text))
        lines.clear()

    for line, starts in marked(markdown):
        if starts is None:
            lines.append(line)
            continue
        close()
        path[:] = [above for above in path if above[0] < starts[0]]
        path.append(starts)
    close()
    return found


def windows(text: str, size: int) -> list[str]:
    """Pieces of at most ``size`` characters, whole paragraphs (then sentences) where possible."""
    pieces: list[str] = []
    while len(text) > size:
        cuts = (text.rfind(mark, size // 3, size) + len(mark.rstrip()) for mark in ("\n\n", "\n", ". ", " "))
        cut = next((cut for cut in cuts if cut > size // 3), size)
        pieces.append(text[:cut].strip())
        text = text[cut:].strip()
    return [piece for piece in [*pieces, text] if piece]


def passages(summary: str, content: str, size: int) -> list[tuple[str, str]]:
    """(heading, text) pairs: the summary first, then each section."""
    parts = [("Summary", piece) for piece in windows(summary, size)] if summary else []
    for path, text in sections(content):
        parts += [(path, piece) for piece in windows(text, size)]
    # An entry of headings alone is still found.
    return parts or [("", piece) for piece in windows(content.strip(), size)]
