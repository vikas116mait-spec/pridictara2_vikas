"""Choose an informative probe. Evidence and selection reasons stay private during a test."""
from collections import Counter, defaultdict

from app.services.cognitive import expected_seconds, is_rushed
from app.services.question_bank import UNSURE
from app.services.question_quality import pattern

DIFFICULTY_LEVELS = {"easy": 0, "medium": 1, "hard": 2, "advanced": 3}


def new_state(min_questions, max_questions):
    return {"target": 1, "answers": [], "current": None, "min": min_questions,
            "max": max_questions, "done": False, "selections": {}}


def _level(q):
    return DIFFICULTY_LEVELS.get(q.get("difficulty"), 1)


def _evidence(answer):
    if answer["selected_option_id"] == UNSURE:
        return "unsure"
    if answer.get("hint_used"):
        return "assisted"
    if not answer["time_spent_seconds"] or is_rushed(answer["time_spent_seconds"], answer.get("expected")):
        return "verify_speed"
    if not answer["is_correct"]:
        return "error"
    if answer["time_spent_seconds"] > answer.get("expected", 110):
        return "careful"
    return "independent"


def record_answer(state, question, selected_option_id, is_correct, time_spent_seconds, answer_changes, hint_used=False):
    answer = {"question_id": question["id"], "concept_id": question["concept_id"],
              "selected_option_id": selected_option_id, "is_correct": is_correct,
              "level": _level(question), "time_spent_seconds": time_spent_seconds,
              "expected": expected_seconds(question), "answer_changes": answer_changes,
              "hint_used": hint_used, "bloom_level": question.get("bloom_level")}
    answer["evidence"] = _evidence(answer)
    state["answers"].append(answer)
    # Move only on corroborating, independently timed answers.
    recent = state["answers"][-2:]
    if len(recent) == 2:
        kinds = {a.get("evidence") for a in recent}
        if kinds == {"error"}:
            state["target"] = max(0, state["target"] - 1)
        elif kinds <= {"independent", "careful"} and not any(a["answer_changes"] for a in recent):
            state["target"] = min(3, state["target"] + 1)


def pick_next(pool, state):
    answers = state["answers"]
    answered = {a["question_id"] for a in answers}
    templates = {pattern(q.get("prompt")) for q in pool if q["id"] in answered}
    available = [q for q in pool if q["id"] not in answered]
    if not available:
        return None
    by_topic = defaultdict(list)
    for a in answers:
        by_topic[a["concept_id"]].append(a)
    stock = Counter(q["concept_id"] for q in available)
    primary = set(state.get("primary", stock))
    history = state.get("history", {})
    prior_ids = set(state.get("used", []))
    target = state["target"]
    last = answers[-1] if answers else {}
    cid = last.get("concept_id")
    sample = by_topic[cid]
    evidence = last.get("evidence")
    focus = set()
    reason = "baseline"
    minimum = 3 if state.get("reassessment") else 2
    if sample:
        errors = sum(a.get("evidence") == "error" for a in sample)
        foundations = {p for p in state.get("upstream", {}).get(cid, [])
                       if stock[p] and len(by_topic[p]) < 2 and p != cid}
        mixed = errors and any(a.get("evidence") in ("independent", "careful") for a in sample)
        if errors >= 2 and foundations and evidence == "error":
            focus, reason = foundations, "check_prerequisite"
        elif stock[cid] and len(sample) < 4:
            reason = {"assisted": "verify_without_help", "unsure": "probe_uncertainty",
                      "verify_speed": "verify_speed", "careful": "check_consistency",
                      "error": "probe_foundation"}.get(evidence, "vary_skill")
            if mixed or last["answer_changes"]:
                reason = "resolve_inconsistency"
            if len(sample) < minimum or (reason != "vary_skill" and len(sample) < 3):
                focus = {cid}
        if not focus:
            reason = "extend_coverage"
    if reason in ("probe_foundation", "probe_uncertainty", "check_prerequisite"):
        target = min(target, 1)
    elif reason in ("check_consistency", "verify_speed", "verify_without_help", "resolve_inconsistency"):
        target = last["level"]

    def rank(q):
        topic = q["concept_id"]
        items = by_topic[topic]
        count = len(items)
        coverage = 0 if 0 < count < minimum else 1 if not count else 2
        distance = abs(_level(q) - target)
        basic = q.get("bloom_level") in ("remember", "understand")
        need_basics = reason in ("probe_foundation", "probe_uncertainty", "check_prerequisite")
        prior = history.get(topic)
        repeated = any(a.get("bloom_level") == q.get("bloom_level") for a in items)
        return (topic not in focus if focus else topic not in primary,
                coverage, count, count + stock[topic] < minimum,
                0 if prior == "weak" else 2 if prior == "mastered" else 1,
                q["id"] in prior_ids, pattern(q.get("prompt")) in templates,
                need_basics and not basic, repeated and not need_basics, distance,
                bool(count and items[-1]["level"] == _level(q)))

    best = min(available, key=rank)
    topic = best["concept_id"]
    if not focus:
        if by_topic[topic]:
            reason = "verify_reassessment" if state.get("reassessment") else "collect_evidence"
        elif history.get(topic) == "weak":
            reason = "revisit_gap"
    state.setdefault("selections", {})[best["id"]] = {
        "reason": reason, "target": target, "prior_answers": len(by_topic[topic]),
        "previous_status": history.get(topic), "trigger": last.get("question_id"),
    }
    return best


def should_stop(pool, state):
    answers = state["answers"]
    n = len(answers)
    if n >= min(state["max"], len(pool)):
        return True
    if n < state["min"] or state.get("reassessment"):
        return False
    kinds = {a.get("evidence") for a in answers[-4:]}
    if kinds not in ({"independent"}, {"error"}) or any(a["answer_changes"] for a in answers[-4:]):
        return False
    counts = Counter(a["concept_id"] for a in answers)
    used = {a["question_id"] for a in answers}
    remaining = {q["concept_id"] for q in pool if q["id"] not in used}
    last = answers[-1]["concept_id"]
    if kinds == {"error"} and any(p in remaining and counts[p] < 2 for p in state.get("upstream", {}).get(last, [])):
        return False
    return not any(counts[cid] == 1 for cid in remaining)


def progress(state):
    return {"answered": len(state["answers"]), "min_questions": state["min"],
            "max_questions": state["max"], "done": state["done"]}
