"""
How a student learns, worked out from one finished test: thinking levels, easy-to-hard, speed against the
expected time, self-checking, focus across the test, mistake types and the score trend.

Everything here is computed from answers the app already records; nothing is stored. Numbers only: the report
page turns them into sentences, so they can be shown in the student's language.
"""

from typing import Any, Dict, List, Optional

# The order the report lists them in, from building blocks to the deepest thinking.
THINKING_LEVELS = ("prerequisite_understanding", "factual_recall", "basic_understanding",
                   "concept_application", "conceptual_reasoning", "higher_order_thinking", "judgement")
DIFFICULTIES = ("easy", "medium", "hard", "advanced")
DEFAULT_SECONDS = {"easy": 75, "medium": 110, "hard": 140, "advanced": 170}
MIN_FOR_FOCUS = 8
# An answer in under this share of the expected time leaves little time to read the question at all.
VERY_FAST_SHARE = 0.25
# When this share of the answers (or more) was very fast, the result may not show what the student knows.
DOUBTFUL_SESSION_SHARE = 0.4  # fewer answers than this cannot show a change from the first half to the second


def expected_seconds(item: Dict[str, Any]) -> int:
    return int(item.get("benchmark_seconds") or DEFAULT_SECONDS.get(item.get("difficulty") or "", 110))


def is_rushed(seconds: Optional[int], expected: Optional[int]) -> bool:
    """An answer given in under a quarter of the expected time: too fast to have read the question properly."""
    return bool(seconds) and seconds > 0 and seconds < (expected or 110) * VERY_FAST_SHARE


def rushed(item: Dict[str, Any]) -> bool:
    return not item.get("unsure") and is_rushed(item.get("time_spent_seconds"), expected_seconds(item))


def speed_of(item: Dict[str, Any]) -> Optional[str]:
    """fluent (right, in time), careful (right, slower), hasty (wrong, very quick) or stuck (wrong, otherwise)."""
    spent = item.get("time_spent_seconds")
    if spent is None or spent <= 0 or item.get("unsure"):
        return None  # an honest "I'm not sure" is neither a rushed nor a stuck answer
    limit = expected_seconds(item)
    if item.get("is_correct"):
        return "fluent" if spent <= limit else "careful"
    return "hasty" if is_rushed(spent, limit) else "stuck"


def _tally(items: List[Dict[str, Any]], key: str, order) -> List[Dict[str, Any]]:
    out = []
    for value in order:
        group = [i for i in items if i.get(key) == value]
        if group:
            out.append({"key": value, "right": sum(1 for i in group if i.get("is_correct")), "total": len(group)})
    return out


def bloom_profile(items):
    return _tally(items, "bloom_level", ("remember", "understand", "apply", "analyse", "evaluate", "create"))


def skill_evidence(items, doubtful=False):
    """Per-level feedback requires three distinct, independent responses with confirmed tags."""
    result = []
    for row in bloom_profile(items):
        group = [i for i in items if i.get("bloom_level") == row["key"]]
        clean = {i["question_id"]: i for i in group if i.get("question_id")
                 and i.get("bloom_source") == "teacher" and not doubtful
                 and not (i.get("hint_used") or i.get("unsure") or i.get("validation_issue") or rushed(i))
                 and (i.get("time_spent_seconds") or 0) > 0}
        correct = sum(bool(i.get("is_correct")) for i in clean.values())
        misses = [i for i in clean.values() if not i.get("is_correct") and i.get("concept_id")]
        detail = {"key": row["key"], "right": correct, "total": len(clean),
                  "provisional": sum(i.get("bloom_source") != "teacher" for i in group),
                  "status": "limited"}
        if len(clean) >= 3:
            ratio = correct / len(clean)
            detail["status"] = "strong" if ratio >= .8 else "practice" if ratio < .6 else "developing"
            if misses and detail["status"] != "strong":
                topic = max(misses, key=lambda x: sum(i["concept_id"] == x["concept_id"] for i in misses))
                detail.update(concept_id=topic["concept_id"], concept_name=topic.get("concept_name"))
        # A learner can revisit a specific miss even if its skill tag still awaits review.
        # This is a practice link only. It must never change the evidence count or status.
        if detail["status"] == "limited":
            example = next((i for i in group if i.get("concept_id") and not i.get("is_correct")
                            and not i.get("validation_issue") and not i.get("unsure")), None)
            if example:
                detail["review_topic"] = {"id": example["concept_id"], "name": example.get("concept_name")}
        result.append(detail)
    return result


def _accuracy(items: List[Dict[str, Any]]) -> Optional[float]:
    return round(sum(1 for i in items if i.get("is_correct")) / len(items), 2) if items else None


def _avg_seconds(items: List[Dict[str, Any]]) -> Optional[int]:
    times = [i["time_spent_seconds"] for i in items if not i.get("unsure") and (i.get("time_spent_seconds") or 0) > 0]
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
    timed = [i for i in items if not i.get("unsure") and (i.get("time_spent_seconds") or 0) > 0]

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
    # (A wrong answer too fast to read the question arrives here already marked as a possible guess.)

    help_used = {
        "on_own": sum(1 for i in items if i.get("is_correct") and not i.get("hint_used")),
        "with_hint": sum(1 for i in items if i.get("is_correct") and i.get("hint_used")),
        "hints": sum(1 for i in items if i.get("hint_used")),
        "unsure": sum(1 for i in items if i.get("unsure")),
    }

    quality = session_quality(items)
    foundations = [i for i in items if i.get("category") == "prerequisite_understanding"]
    on_level = [i for i in items if i.get("category") != "prerequisite_understanding"]
    return {
        "thinking": _tally(items, "category", THINKING_LEVELS),
        "bloom": bloom_profile(items),
        "bloom_provisional": sum(1 for i in items if i.get("bloom_level") and i.get("bloom_source") != "teacher"),
        "difficulty": _tally(items, "difficulty", DIFFICULTIES),
        "speed": speed,
        "pace": {"avg_seconds": _avg_seconds(timed),
                 "expected_seconds": round(sum(expected_seconds(i) for i in timed) / len(timed)) if timed else None},
        "self_check": self_check,
        "focus": focus,
        "mistakes": dict(sorted(mistakes.items(), key=lambda kv: -kv[1])),
        "help": help_used,
        "session_quality": quality,
        "bloom_evidence": skill_evidence(items, quality["doubtful"]),
        "measures": measures(items),
        "foundations": {"right": sum(1 for i in foundations if i.get("is_correct")), "total": len(foundations)}
        if foundations else None,
        "on_level": {"right": sum(1 for i in on_level if i.get("is_correct")), "total": len(on_level)}
        if foundations and on_level else None,
        "history": history or [],
    }


def session_quality(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Whether the timing suggests the test was really attempted. Only what was measured: how many answers came in
    under a quarter of the expected time. It says nothing about intent; the teacher decides with a short recheck.
    """
    timed = [i for i in items if not i.get("unsure") and (i.get("time_spent_seconds") or 0) > 0]
    fast = [i for i in timed if rushed(i)]
    return {
        "very_fast": len(fast),
        "timed": len(timed),
        "doubtful": bool(timed) and len(timed) >= 5 and len(fast) / len(timed) >= DOUBTFUL_SESSION_SHARE,
        # How the expected time is set, so the report can say it.
        "expected_from": "question" if any(i.get("benchmark_seconds") for i in timed) else "difficulty",
    }


# ---------------------------------------------------------------------------------------------------------------
# Measures: the student judged on several separate things, each from 0 to 100 with the answers it rests on.
# ---------------------------------------------------------------------------------------------------------------
BASIC_LEVELS = ("factual_recall", "prerequisite_understanding", "basic_understanding")
REASONING_LEVELS = ("judgement", "concept_application", "conceptual_reasoning", "higher_order_thinking")
HARD = ("hard", "advanced")
DIFFICULTY_RANK = {d: n for n, d in enumerate(DIFFICULTIES)}
# The fewest answers (or pairs, or changes) a measure needs before it says anything.
MIN_ANSWERS = {"effort": 5, "trying": 3, "basics": 2, "reasoning": 2, "harder": 2, "consistency": 3,
               "self_correction": 2, "honesty": 3}
STRONG, OKAY = 75, 50


def _measure(key: str, part: int, whole: int) -> Dict[str, Any]:
    enough = whole >= MIN_ANSWERS[key]
    value = round(100 * part / whole) if enough and whole else None
    band = None if value is None else ("strong" if value >= STRONG else "okay" if value >= OKAY else "low")
    return {"key": key, "value": value, "part": part, "whole": whole, "band": band}


def _consistency(items: List[Dict[str, Any]]) -> tuple:
    """
    Pairs of answers of different difficulty with different results. In a steady pattern the easier one is the right
    one; many harder-right-but-easier-wrong pairs point to guessing or to gaps in the basics.
    """
    ranked = [(DIFFICULTY_RANK[i["difficulty"]], bool(i.get("is_correct"))) for i in items
              if i.get("difficulty") in DIFFICULTY_RANK]  # "I'm not sure" counts as not known
    steady = pairs = 0
    for n, (rank_a, right_a) in enumerate(ranked):
        for rank_b, right_b in ranked[n + 1:]:
            if rank_a == rank_b or right_a == right_b:
                continue
            pairs += 1
            easier_right = right_a if rank_a < rank_b else right_b
            steady += 1 if easier_right else 0
    return steady, pairs


def measures(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    effort: answers given with time to read the question. trying: right answers among those. basics and reasoning:
    right answers by kind of question. harder: right answers on hard questions. consistency: a steady easy-to-hard
    pattern. self_correction: changed answers that ended right. honesty: of the answers that were not right, how many
    the student marked "I'm not sure" instead of a confident wrong answer.
    """
    timed = [i for i in items if not i.get("unsure") and (i.get("time_spent_seconds") or 0) > 0]
    read = [i for i in timed if not rushed(i)]
    basics = [i for i in items if i.get("category") in BASIC_LEVELS]
    reasoning = [i for i in items if i.get("category") in REASONING_LEVELS]
    harder = [i for i in items if i.get("difficulty") in HARD]
    changed = [i for i in items if (i.get("answer_changes") or 0) > 0 or i.get("first_selected_option_id")]
    not_right = [i for i in items if not i.get("is_correct") and not rushed(i)]

    def right(group):
        return sum(1 for i in group if i.get("is_correct"))

    steady, pairs = _consistency(items)
    return [
        _measure("effort", len(read), len(timed)),
        _measure("trying", right(read), len(read)),
        _measure("basics", right(basics), len(basics)),
        _measure("reasoning", right(reasoning), len(reasoning)),
        _measure("harder", right(harder), len(harder)),
        _measure("consistency", steady, pairs),
        _measure("self_correction", right(changed), len(changed)),
        _measure("honesty", sum(1 for i in not_right if i.get("unsure")), len(not_right)),
    ]
