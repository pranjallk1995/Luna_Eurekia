"""Split an entry's Markdown into passages that keep their headings."""

import re

HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")
FENCE = re.compile(r"^\s*(```|~~~)")


def sections(markdown: str) -> list[tuple[str, str]]:
    """Each section's heading path ("Payments > UPI") and text; a # inside a code block is not a heading."""
    found: list[tuple[str, str]] = []
    path: list[tuple[int, str]] = []
    lines: list[str] = []
    fence = ""

    def close() -> None:
        text = "\n".join(lines).strip()
        if text:
            found.append((" > ".join(title for _, title in path), text))
        lines.clear()

    for line in markdown.splitlines():
        mark = FENCE.match(line)
        if mark:
            fence = "" if fence == mark[1] else fence or mark[1]
        heading = None if fence or mark else HEADING.match(line)
        if heading:
            close()
            level = len(heading[1])
            while path and path[-1][0] >= level:
                path.pop()
            path.append((level, heading[2]))
        else:
            lines.append(line)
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
    for heading, text in sections(content):
        parts += [(heading, piece) for piece in windows(text, size)]
    # An entry of headings alone is still found.
    return parts or [("", piece) for piece in windows(content.strip(), size)]
