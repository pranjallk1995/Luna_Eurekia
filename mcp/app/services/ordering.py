"""Order entries so those about alike things sit together, as Luna Visia, Vibia and Lexia do."""

from collections.abc import Callable

MAX_SMOOTHING_PASSES = 8
Pairs = dict[tuple[str, str], float]


def by_similarity(ids: list[str], pairs: Pairs) -> list[str]:
    """Start at the first entry, always step to the most similar one left, then reverse stretches of the path while
    that raises the neighbors' total similarity (2-opt). ids are newest first, which settles ties."""
    def alike(a: str, b: str) -> float:
        return pairs.get((a, b), pairs.get((b, a), 0.0))

    left, path = list(ids), []
    while left:
        following = max(left, key=lambda entry: alike(path[-1], entry)) if path else left[0]
        left.remove(following)
        path.append(following)
    for _ in range(MAX_SMOOTHING_PASSES):
        if not improve(path, alike):
            break
    return path


def improve(path: list[str], alike: Callable[[str, str], float]) -> bool:
    """One 2-opt pass over the path; whether it reversed any stretch."""
    improved = False
    for i in range(1, len(path) - 1):
        for j in range(i + 1, len(path)):
            before, after = alike(path[i - 1], path[i]), alike(path[i - 1], path[j])
            if j + 1 < len(path):
                before += alike(path[j], path[j + 1])
                after += alike(path[i], path[j + 1])
            if after > before + 1e-9:
                path[i:j + 1] = reversed(path[i:j + 1])
                improved = True
    return improved
