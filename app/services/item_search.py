from heapq import nlargest

from rapidfuzz import fuzz, utils


def search_names(query: str, names: list[str], limit: int) -> list[tuple[str, float]]:
    normalized = utils.default_process(query)
    if not normalized:
        return []
    matches = []
    for name in names:
        candidate = utils.default_process(name)
        score = fuzz.ratio(normalized, candidate)
        if normalized in candidate:
            score = max(score, 90.0)
        if score >= 75:
            matches.append((name, round(score, 2)))
    return nlargest(limit, matches, key=lambda match: (match[1], -len(match[0])))
