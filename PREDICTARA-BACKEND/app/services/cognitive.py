"""
How a student learns, worked out from one finished test: thinking levels, easy-to-hard, speed against the
expected time, self-checking, focus across the test, mistake types and the score trend.

Everything here is computed from answers the app already records; nothing is stored. Numbers only: the report
page turns them into sentences, so they can be shown in the student's language.
"""

from typing import Any, Dict, List, Optional

# The order the report lists them in, from building blocks to the deepest thinking.
THINKING_LEVELS = ("prerequisite_understanding", "basic_understanding", "concept_application",
                   "conceptual_reasoning", "higher_order_thinking")
DIFFICULTIES = ("easy", "medium", "hard", "advanced")
DEFAULT_SECONDS = {"easy": 75, "medium": 110, "hard": 140, "advanced": 170}
# A wrong answer given in under this share of the expected time is probably a guess or a rushed read.
HASTY_SHARE = 0.35
MIN_FOR_FOCUS = 8
# An answer in under this share of the expected time leaves little time to read the question at all.
VERY_FAST_SHARE = 0.25
# When this share of the answers (or more) was very fast, the result may not show what the student knows.
DOUBTFUL_SESSION_SHARE = 0.4  # fewer answers than this cannot show a change from the first half to the second


def expected_seconds(item: Dict[str, Any]) -> int:
    return int(item.get("benchmark_seconds") or DEFAULT_SECONDS.get(item.get("difficulty") or "", 110))


def speed_of(item: Dict[str, Any]) -> Optional[str]:
    """fluent (right, in time), careful (right, slower), hasty (wrong, very quick) or stuck (wrong, otherwise)."""
    spent = item.get("time_spent_seconds")
    if spent is None or spent <= 0 or item.get("unsure"):
        return None  # an honest "I'm not sure" is neither a rushed nor a stuck answer
    limit = expected_seconds(item)
    if item.get("is_correct"):
        return "fluent" if spent <= limit else "careful"
    return "hasty" if spent < limit * HASTY_SHARE else "stuck"


def _tally(items: List[Dict[str, Any]], key: str, order) -> List[Dict[str, Any]]:
    out = []
    for value in order:
        group = [i for i in items if i.get(key) == value]
        if group:
            out.append({"key": value, "right": sum(1 for i in group if i.get("is_correct")), "total": len(group)})
    return out


def _accuracy(items: List[Dict[str, Any]]) -> Optional[float]:
    return round(sum(1 for i in items if i.get("is_correct")) / len(items), 2) if items else None


def _avg_seconds(items: List[Dict[str, Any]]) -> Optional[int]:
    times = [i["time_spent_seconds"] for i in items if (i.get("time_spent_seconds") or 0) > 0]
    return round(sum(times) / len(times)) if times else None


def cognitive_profile(items: List[Dict[str, Any]], history: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """
    items: the graded answers in the order they were answered (see reports._graded_items).
    history: this student's earlier results, oldest first: [{report_id, date, accuracy, subject}].
    """
    if not items:
        return {}
    speed: Dict[str, int] = {"fluent": 0, "careful": 0, "hasty": 0, "stuck": 0}
    for i in items:
        s = speed_of(i)
        if s:
            speed[s] += 1
    timed = [i for i in items if (i.get("time_spent_seconds") or 0) > 0]

    changed = [i for i in items if (i.get("answer_changes") or 0) > 0 or i.get("first_selected_option_id")]
    self_check = {
        "changed": len(changed),
        "to_correct": sum(1 for i in changed if i.get("is_correct") and not i.get("first_attempt_correct")),
        "to_incorrect": sum(1 for i in changed if not i.get("is_correct") and i.get("first_attempt_correct")),
    }
    self_check["no_effect"] = self_check["changed"] - self_check["to_correct"] - self_check["to_incorrect"]

    focus = None
    if len(items) >= MIN_FOR_FOCUS:
        half = len(items) // 2
        first, second = items[:half], items[half:]
        focus = {"first_half": _accuracy(first), "second_half": _accuracy(second),
                 "first_half_seconds": _avg_seconds(first), "second_half_seconds": _avg_seconds(second)}

    mistakes: Dict[str, int] = {}
    for i in items:
        if not i.get("is_correct") and i.get("mistake_type"):
            mistakes[i["mistake_type"]] = mistakes.get(i["mistake_type"], 0) + 1

    help_used = {
        "on_own": sum(1 for i in items if i.get("is_correct") and not i.get("hint_used")),
        "with_hint": sum(1 for i in items if i.get("is_correct") and i.get("hint_used")),
        "hints": sum(1 for i in items if i.get("hint_used")),
        "unsure": sum(1 for i in items if i.get("unsure")),
    }

    foundations = [i for i in items if i.get("category") == "prerequisite_understanding"]
    on_level = [i for i in items if i.get("category") != "prerequisite_understanding"]
    return {
        "thinking": _tally(items, "category", THINKING_LEVELS),
        "difficulty": _tally(items, "difficulty", DIFFICULTIES),
        "speed": speed,
        "pace": {"avg_seconds": _avg_seconds(items),
                 "expected_seconds": round(sum(expected_seconds(i) for i in timed) / len(timed)) if timed else None},
        "self_check": self_check,
        "focus": focus,
        "mistakes": dict(sorted(mistakes.items(), key=lambda kv: -kv[1])),
        "help": help_used,
        "session_quality": _session_quality(items),
        "foundations": {"right": sum(1 for i in foundations if i.get("is_correct")), "total": len(foundations)}
        if foundations else None,
        "on_level": {"right": sum(1 for i in on_level if i.get("is_correct")), "total": len(on_level)}
        if foundations and on_level else None,
        "history": history or [],
    }


def _session_quality(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Whether the timing suggests the test was really attempted. Only what was measured: how many answers came in
    under a quarter of the expected time. It says nothing about intent; the teacher decides with a short recheck.
    """
    timed = [i for i in items if (i.get("time_spent_seconds") or 0) > 0]
    fast = [i for i in timed if i["time_spent_seconds"] < expected_seconds(i) * VERY_FAST_SHARE]
    return {
        "very_fast": len(fast),
        "timed": len(timed),
        "doubtful": bool(timed) and len(timed) >= 5 and len(fast) / len(timed) >= DOUBTFUL_SESSION_SHARE,
        # How the expected time is set, so the report can say it.
        "expected_from": "question" if any(i.get("benchmark_seconds") for i in timed) else "difficulty",
    }
