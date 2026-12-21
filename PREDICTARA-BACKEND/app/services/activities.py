"""
Follow-up activities: the loop after a report finding. Check the finding, teach, try alone, think back, and check
again a week later with a question the student has not seen.

An activity is a JSON file in app/data/activities. Its questions are multiple choice, so the server marks them; each
wrong option names the rubric checks it fails (for perimeter vs area: the measure, the working, the unit), so the
rubric fills itself in and the teacher can still change it. This module is pure: it works on a follow-up's state as a
plain dict, and the router stores it.

State (one follow-up): {"stage", "answers": {item_id: {...}}, "recheck_item_id", "recheck_due_at", "recheck_early"}.
"""

import copy
import hashlib
import json
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

ACTIVITY_DIR = Path(__file__).resolve().parent.parent / "data" / "activities"
STAGES = ("verify", "teach", "apply", "reflect", "recheck", "done")
# Stages whose questions are done alone, without hints: these are the evidence the rubric is scored on.
SCORED_STAGES = ("verify", "apply", "recheck")
VERDICTS = ("confirmed", "revised", "dismissed")
MAX_TEXT = 600
MIN_REFLECTION = 3


class ActivityError(ValueError):
    """An answer the loop cannot take (wrong question, wrong stage, too early). The message is shown as is."""


@lru_cache(maxsize=1)
def _load() -> Dict[str, dict]:
    out = {}
    for path in sorted(ACTIVITY_DIR.glob("*.json")):
        activity = json.loads(path.read_text(encoding="utf-8"))
        out[activity["id"]] = activity
    return out


def get(activity_id: str) -> Optional[dict]:
    return _load().get(activity_id)


def all_activities() -> List[dict]:
    return list(_load().values())


def for_concept(concept_id: Optional[str]) -> List[dict]:
    """Activities that check a finding on this topic."""
    return [a for a in _load().values() if concept_id and concept_id in a.get("applies_to", [])]


def tr(value: Any, lang: str) -> Any:
    """The text in the student's language, or English."""
    if isinstance(value, dict) and "en" in value:
        return value.get(lang) or value["en"]
    return value


def new_state() -> Dict[str, Any]:
    return {"stage": "verify", "answers": {}, "recheck_item_id": None, "recheck_due_at": None, "recheck_early": False}


# ---------------------------------------------------------------------------------------------------------------
# Items and progress
# ---------------------------------------------------------------------------------------------------------------
def stage_items(activity: dict, stage: str, state: dict) -> List[dict]:
    block = activity["stages"].get(stage) or {}
    if stage == "recheck":
        item = next((i for i in block.get("pool", []) if i["id"] == state.get("recheck_item_id")), None)
        return [item] if item else []
    return list(block.get("items", []))


def _complete(item: dict, answer: Optional[dict]) -> bool:
    if not answer:
        return False
    if item["kind"] == "text":
        return True
    return bool(answer.get("correct")) or len(answer.get("tries", [])) >= item.get("tries", 1)


def current_item(activity: dict, state: dict) -> Optional[dict]:
    """The next question to answer, or None (finished, or waiting for the week to pass)."""
    if state["stage"] == "done":
        return None
    for item in stage_items(activity, state["stage"], state):
        if not _complete(item, state["answers"].get(item["id"])):
            return item
    return None


def recheck_open(state: dict, now: datetime) -> bool:
    due = state.get("recheck_due_at")
    return state["stage"] == "recheck" and (bool(state.get("recheck_early")) or (due is not None and now >= due))


def _pick_recheck(activity: dict, seed: str) -> str:
    """One question from the pool, fixed per follow-up, so a reload never swaps it."""
    pool = activity["stages"]["recheck"]["pool"]
    n = int(hashlib.sha256(seed.encode()).hexdigest(), 16) % len(pool)
    return pool[n]["id"]


def _advance(activity: dict, state: dict, now: datetime, seed: str) -> None:
    """Moves to the next stage once every question in this one is done."""
    while state["stage"] != "done" and current_item(activity, state) is None:
        stage = state["stage"]
        if stage == "verify":
            all_right = all(state["answers"].get(i["id"], {}).get("correct") for i in stage_items(activity, "verify", state))
            # Nothing to teach when the check found no mix-up: go straight to trying alone.
            state["stage"] = "apply" if all_right else "teach"
            if all_right:
                state["teach_skipped"] = True
        elif stage == "teach":
            state["stage"] = "apply"
        elif stage == "apply":
            state["stage"] = "reflect"
        elif stage == "reflect":
            state["stage"] = "recheck"
            state["recheck_item_id"] = _pick_recheck(activity, seed)
            state["recheck_due_at"] = now + timedelta(days=int(activity.get("recheck_after_days", 7)))
            return  # the recheck waits for the week to pass
        elif stage == "recheck":
            state["stage"] = "done"


def answer(activity: dict, state: dict, item_id: str, *, option_id: Optional[str] = None, text: Optional[str] = None,
           explanation: Optional[str] = None, used_hint: bool = False, now: datetime, seed: str) -> Dict[str, Any]:
    """
    Records one answer and returns (new_state, feedback). Only the current question can be answered.
    Feedback: {"correct", "correct_option_id" (once the question is finished), "cue" (teach, first wrong try),
    "solution" (teach, finished), "finished"}.
    """
    state = copy.deepcopy(state)
    item = current_item(activity, state)
    if state["stage"] == "recheck" and not recheck_open(state, now):
        raise ActivityError("The recheck opens one week after the lesson.")
    if item is None or item["id"] != item_id:
        raise ActivityError("This is not the question to answer now.")
    stage = state["stage"]
    record = state["answers"].get(item_id) or {"stage": stage, "tries": [], "hint": False}
    clean_text = " ".join((text or "").split())[:MAX_TEXT]
    if item["kind"] == "text":
        if len(clean_text) < MIN_REFLECTION:
            raise ActivityError("Write a few words.")
        record.update({"text": clean_text, "at": now.isoformat()})
        state["answers"][item_id] = record
        _advance(activity, state, now, seed)
        return {"state": state, "feedback": {"finished": True}}

    option = next((o for o in item["options"] if o["id"] == option_id), None)
    if option is None:
        raise ActivityError("Choose one of the answers.")
    record["tries"].append(option["id"])
    record["hint"] = bool(record["hint"] or (used_hint and stage == "teach"))
    record["correct"] = bool(option.get("correct"))
    if explanation is not None and len(record["tries"]) == 1:
        record["explanation"] = " ".join(explanation.split())[:MAX_TEXT] or None
    record["at"] = now.isoformat()
    finished = _complete(item, record)
    if finished:
        record["help"] = _help(record)
    state["answers"][item_id] = record

    feedback: Dict[str, Any] = {"correct": record["correct"], "finished": finished}
    if finished:
        feedback["correct_option_id"] = _right_option(item)
        if stage == "teach" and item.get("solution"):
            feedback["solution"] = item["solution"]
    elif stage == "teach" and item.get("cue"):
        feedback["cue"] = item["cue"]
    _advance(activity, state, now, seed)
    return {"state": state, "feedback": feedback}


def _right_option(item: dict) -> Optional[str]:
    return next((o["id"] for o in item.get("options", []) if o.get("correct")), None)


def _help(record: dict) -> str:
    """How much support the answer needed: on_own, after_hint, second_try or after_solution."""
    if not record.get("correct"):
        return "after_solution"
    if len(record["tries"]) > 1:
        return "second_try"
    return "after_hint" if record.get("hint") else "on_own"


# ---------------------------------------------------------------------------------------------------------------
# Rubric and summary
# ---------------------------------------------------------------------------------------------------------------
def rubric_for(activity: dict, state: dict, stage: str) -> Optional[Dict[str, bool]]:
    """Each check passes unless a first answer in this stage failed it; None before the stage has answers."""
    items = [i for i in stage_items(activity, stage, state) if i["kind"] == "choice"]
    firsts = []
    for item in items:
        rec = state["answers"].get(item["id"])
        if rec and rec.get("tries"):
            firsts.append(next((o for o in item["options"] if o["id"] == rec["tries"][0]), {}))
    if not firsts:
        return None
    return {c["id"]: not any(c["id"] in (o.get("fails") or []) for o in firsts) for c in activity["rubric"]}


def _score(activity: dict, state: dict, stage: str) -> Optional[Dict[str, Any]]:
    items = [i for i in stage_items(activity, stage, state) if i["kind"] == "choice"]
    done = [state["answers"][i["id"]] for i in items if i["id"] in state["answers"]]
    if not done:
        return None
    return {
        "right": sum(1 for i in items if _first_right(i, state)),
        "total": len(items),
        "rubric": rubric_for(activity, state, stage),
    }


def _first_right(item: dict, state: dict) -> bool:
    rec = state["answers"].get(item["id"])
    if not rec or not rec.get("tries"):
        return False
    return bool(next((o for o in item["options"] if o["id"] == rec["tries"][0]), {}).get("correct"))


def summary(activity: dict, state: dict, teacher_rubric: Optional[Dict[str, bool]] = None) -> Dict[str, Any]:
    """What happened at each stage, for the teacher, the parent and the report's concept history."""
    out: Dict[str, Any] = {stage: _score(activity, state, stage) for stage in SCORED_STAGES}
    teach = stage_items(activity, "teach", state)
    helps = [state["answers"].get(i["id"], {}).get("help") for i in teach]
    out["teach"] = None if not any(helps) else {
        "total": len(teach),
        **{h: helps.count(h) for h in ("on_own", "after_hint", "second_try", "after_solution")},
    }
    out["teach_skipped"] = bool(state.get("teach_skipped"))
    reflection = next((state["answers"].get(i["id"], {}).get("text") for i in stage_items(activity, "reflect", state)), None)
    out["reflection"] = reflection
    # What the check suggests about the report's finding, before the teacher decides.
    v = out["verify"]
    out["check_suggests"] = None if not v or state["stage"] == "verify" else (
        "not_seen" if v["right"] == v["total"] else "seen")
    out["outcome"] = _outcome(out, teacher_rubric) if state["stage"] == "done" else None
    out["recheck_early"] = bool(state.get("recheck_early"))
    return out


def _outcome(s: Dict[str, Any], teacher_rubric: Optional[Dict[str, bool]]) -> Optional[str]:
    """secure: right a week later with every check passed; improving: right or partly; not_yet: still mixed up."""
    r = s.get("recheck")
    if not r:
        return None
    checks = teacher_rubric or r.get("rubric") or {}
    if r["right"] == r["total"] and all(checks.values()):
        return "secure"
    return "improving" if r["right"] or any(checks.values()) else "not_yet"


def status(state: dict, reviewed: bool, now: datetime) -> str:
    """not_started, in_progress, waiting_week, recheck_ready, to_review or closed."""
    if reviewed:
        return "closed"
    stage = state["stage"]
    if stage == "done":
        return "to_review"
    if stage == "recheck":
        return "recheck_ready" if recheck_open(state, now) else "waiting_week"
    return "not_started" if not state["answers"] else "in_progress"


# ---------------------------------------------------------------------------------------------------------------
# What each viewer sees
# ---------------------------------------------------------------------------------------------------------------
def _item_view(item: dict, stage: str, record: Optional[dict], lang: str, staff: bool) -> Dict[str, Any]:
    finished = _complete(item, record)
    view: Dict[str, Any] = {"id": item["id"], "kind": item["kind"], "prompt": tr(item["prompt"], lang)}
    if item["kind"] == "choice":
        view["options"] = [{"id": o["id"], "text": tr(o["text"], lang)} for o in item["options"]]
        view["explain"] = bool(item.get("explain"))
        view["explain_prompt"] = tr(item.get("explain_prompt"), lang)
        view["tries"] = item.get("tries", 1)
        if stage == "teach":
            view["hint"] = tr(item.get("hint"), lang)
        if finished or staff:
            view["correct_option_id"] = _right_option(item)
        if finished and stage == "teach":
            view["solution"] = tr(item.get("solution"), lang)
        if staff:
            view["fails"] = {o["id"]: o.get("fails") or [] for o in item["options"]}
    if record:
        view["answer"] = {k: record.get(k) for k in ("tries", "correct", "help", "hint", "explanation", "text")}
        if record.get("tries") and not record.get("correct") and not finished and stage == "teach":
            view["cue"] = tr(item.get("cue"), lang)
    return view


def view(activity: dict, state: dict, lang: str, staff: bool, now: datetime) -> Dict[str, Any]:
    """The whole loop for the page: stages, answered and current questions, never an unanswered question's key."""
    current = current_item(activity, state)
    stages = []
    for stage in STAGES[:-1]:
        block = activity["stages"].get(stage) or {}
        items = stage_items(activity, stage, state)
        reached = STAGES.index(state["stage"]) >= STAGES.index(stage)
        shown = []
        for item in items:
            record = state["answers"].get(item["id"])
            # The student sees questions answered so far and the current one; staff see the whole stage once reached.
            if record or (current and item["id"] == current["id"]) or (staff and reached):
                shown.append(_item_view(item, stage, record, lang, staff))
        stages.append({
            "id": stage,
            "title": tr(block.get("title"), lang),
            "intro": tr(block.get("intro"), lang),
            "reached": reached,
            "skipped": stage == "teach" and bool(state.get("teach_skipped")),
            "items": shown,
            "example": _example(block.get("example"), lang) if stage == "teach" and reached else None,
        })
    due = state.get("recheck_due_at")
    return {
        "title": tr(activity["title"], lang),
        "summary_text": tr(activity.get("summary"), lang),
        "stage": state["stage"],
        "current_item_id": current["id"] if current and (state["stage"] != "recheck" or recheck_open(state, now)) else None,
        "recheck_due_at": due.isoformat() + "Z" if isinstance(due, datetime) else None,
        "recheck_open": recheck_open(state, now),
        "rubric": [{"id": c["id"], "label": tr(c["label"], lang)} for c in activity["rubric"]],
        "stages": stages,
    }


def _example(example: Optional[dict], lang: str) -> Optional[dict]:
    if not example:
        return None
    return {"title": tr(example.get("title"), lang), "figure": example.get("figure"),
            "steps": [tr(s, lang) for s in example.get("steps", [])], "tip": tr(example.get("tip"), lang)}
