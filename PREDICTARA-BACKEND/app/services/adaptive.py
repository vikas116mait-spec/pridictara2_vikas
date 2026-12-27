"""
Adaptive diagnostic: serves one question at a time, adjusting difficulty to the student's answers.

Strategy (a simple staircase, transparent to teachers):
- Difficulty levels: easy(0) < medium(1) < hard(2) < advanced(3). Start at medium.
- Correct answer -> target one level harder; wrong answer -> one level easier.
- The next question prefers a concept that has exactly one answer (two answers per concept are needed before
  the diagnosis will call it a gap), then an untouched concept, then the rest; ties break by closeness to the
  target difficulty, then pool order.
- Stop at the maximum length, when the pool runs out, or once past the minimum length when the last
  four answers agree (all right or all wrong): the estimate has stabilised.
"""

from typing import Any, Dict, List, Optional

DIFFICULTY_LEVELS = {"easy": 0, "medium": 1, "hard": 2, "advanced": 3}
LEVEL_NAMES = {v: k for k, v in DIFFICULTY_LEVELS.items()}
START_LEVEL = 1


def new_state(min_questions: int, max_questions: int) -> Dict[str, Any]:
    return {
        "target": START_LEVEL,
        "answers": [],  # [{question_id, selected_option_id, is_correct, level, time_spent_seconds, answer_changes}]
        "current": None,
        "min": min_questions,
        "max": max_questions,
        "done": False,
    }


def _level(question: dict) -> int:
    return DIFFICULTY_LEVELS.get(question.get("difficulty", "medium"), 1)


def pick_next(pool: List[dict], state: Dict[str, Any]) -> Optional[dict]:
    answered = {a["question_id"] for a in state["answers"]}
    per_concept: Dict[str, int] = {}
    for a in state["answers"]:
        per_concept[a["concept_id"]] = per_concept.get(a["concept_id"], 0) + 1
    target = state["target"]
    candidates = [(i, q) for i, q in enumerate(pool) if q["id"] not in answered]
    if not candidates:
        return None
    def coverage_rank(concept_id: str) -> int:
        n = per_concept.get(concept_id, 0)
        if state.get("reassessment"):
            # On a recheck prefer completing a three-question sample before changing topic.
            return 0 if 0 < n < 3 else (1 if n == 0 else 2)
        return 0 if n == 1 else (1 if n == 0 else 2)

    _, best = min(
        candidates,
        key=lambda iq: (coverage_rank(iq[1]["concept_id"]), abs(_level(iq[1]) - target), iq[0]),
    )
    return best


def should_stop(pool: List[dict], state: Dict[str, Any]) -> bool:
    n = len(state["answers"])
    if n >= state["max"] or n >= len(pool):
        return True
    if n >= state["min"]:
        last = [a["is_correct"] for a in state["answers"][-4:]]
        if len(last) == 4 and len(set(last)) == 1:
            return True
    return False


def record_answer(state: Dict[str, Any], question: dict, selected_option_id: str, is_correct: bool,
                  time_spent_seconds: int, answer_changes: int) -> None:
    state["answers"].append({
        "question_id": question["id"],
        "concept_id": question["concept_id"],
        "selected_option_id": selected_option_id,
        "is_correct": is_correct,
        "level": _level(question),
        "time_spent_seconds": time_spent_seconds,
        "answer_changes": answer_changes,
    })
    step = 1 if is_correct else -1
    state["target"] = max(0, min(state.get("max_level", 3), state["target"] + step))


def progress(state: Dict[str, Any]) -> Dict[str, Any]:
    answers = state["answers"]
    return {
        "answered": len(answers),
        "min_questions": state["min"],
        "max_questions": state["max"],
        "current_level": LEVEL_NAMES[state["target"]],
        "level_count": state.get("max_level", 3) + 1,
        "level_path": [LEVEL_NAMES[a["level"]] for a in answers],
        "done": state["done"],
    }
