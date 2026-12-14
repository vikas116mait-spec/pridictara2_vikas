"""
AI-assisted curriculum authoring: breaks a chapter into concepts and writes real multiple-choice questions.

Every generated question goes through a second, independent Gemini pass that solves it without seeing the answer
key. A question is kept as usable only when that pass lands on the same option; anything else is either dropped or
saved as 'needs_revision' so a teacher has to approve it before a student ever sees it.
"""

import random
import re
import uuid
from typing import Any, Dict, List, Optional, Tuple

from app.models.schemas import ErrorCategory, Question, QuestionOption
from app.services.gemini_service import gemini_service

AI_AUTHOR = "AI draft (Gemini)"
TEST_CATEGORIES = (
    "basic_understanding", "concept_application", "conceptual_reasoning", "higher_order_thinking",
)
DIFFICULTIES = ("easy", "medium", "hard", "advanced")
BENCHMARK_SECONDS = {"easy": 75, "medium": 110, "hard": 140, "advanced": 170}

CONCEPTS_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "concepts": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "name": {"type": "STRING"},
                    "description": {"type": "STRING"},
                    "builds_on": {"type": "ARRAY", "items": {"type": "INTEGER"}},
                },
                "required": ["name", "description"],
            },
        }
    },
    "required": ["concepts"],
}

QUESTIONS_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "questions": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "use": {"type": "STRING", "enum": ["test", "practice"]},
                    "difficulty": {"type": "STRING", "enum": list(DIFFICULTIES)},
                    "category": {"type": "STRING", "enum": list(TEST_CATEGORIES)},
                    "prompt": {"type": "STRING"},
                    "options": {
                        "type": "ARRAY",
                        "items": {
                            "type": "OBJECT",
                            "properties": {
                                "text": {"type": "STRING"},
                                "is_correct": {"type": "BOOLEAN"},
                                "mistake_type": {"type": "STRING", "enum": [e.value for e in ErrorCategory]},
                                "why": {"type": "STRING"},
                            },
                            "required": ["text", "is_correct", "why"],
                        },
                    },
                    "solution_steps": {"type": "ARRAY", "items": {"type": "STRING"}},
                },
                "required": ["use", "difficulty", "category", "prompt", "options", "solution_steps"],
            },
        }
    },
    "required": ["questions"],
}

CHECK_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "answers": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "n": {"type": "INTEGER"},
                    "answer": {"type": "STRING", "enum": ["A", "B", "C", "D", "NONE", "MULTIPLE", "UNCLEAR"]},
                },
                "required": ["n", "answer"],
            },
        }
    },
    "required": ["answers"],
}


class AIUnavailable(Exception):
    """Gemini is not configured, is rate limited, or returned nothing usable."""


def _clean(value: Any, limit: int) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def _call(purpose: str, prompt: str, schema: dict, *, max_tokens: int, temperature: float, thinking: int) -> Any:
    raw = gemini_service._generate(
        purpose, [{"text": prompt}], max_tokens=max_tokens, temperature=temperature, schema=schema,
        timeout=90, uncapped=True, thinking_budget=thinking,
    )
    parsed = gemini_service._parse_json(raw) if raw else None
    if not isinstance(parsed, dict):
        reason = gemini_service.get_stats().get("last_error") or "no usable answer"
        raise AIUnavailable(str(reason)[:200])
    return parsed


# -------------------------------------------------------------
# Concepts
# -------------------------------------------------------------
def suggest_concepts(
    chapter_name: str, grade: int, subject: str, existing: List[str], count: int = 5
) -> List[Dict[str, Any]]:
    """Concepts a chapter should be broken into, in teaching order. builds_on holds indexes of earlier items."""
    have = "; ".join(_clean(e, 80) for e in existing[:20]) or "none yet"
    prompt = (
        f"You are a curriculum designer for the Indian NCERT syllabus. Break the Class {grade} {subject} chapter "
        f"\"{_clean(chapter_name, 120)}\" into {count} distinct, assessable concepts in the order they are taught.\n"
        f"Concepts already recorded for this chapter (do not repeat them): {have}.\n"
        "Each concept needs a short name (2-6 words) and a one-sentence description of exactly what a student "
        "should be able to do. A concept must be narrow enough that 5 multiple-choice questions can test it.\n"
        "builds_on lists the zero-based positions of EARLIER concepts in your list that must be understood first "
        "(empty for the first concept)."
    )
    parsed = _call("content_concepts", prompt, CONCEPTS_SCHEMA, max_tokens=1500, temperature=0.3, thinking=0)
    seen = {_norm(e) for e in existing}
    out: List[Dict[str, Any]] = []
    for item in parsed.get("concepts") or []:
        if not isinstance(item, dict):
            continue
        name, desc = _clean(item.get("name"), 120), _clean(item.get("description"), 400)
        if len(name) < 3 or _norm(name) in seen:
            continue
        seen.add(_norm(name))
        builds = [b for b in (item.get("builds_on") or []) if isinstance(b, int) and 0 <= b < len(out)]
        out.append({"name": name, "description": desc or name, "builds_on": sorted(set(builds))})
        if len(out) >= count:
            break
    if not out:
        raise AIUnavailable("The AI did not return any new concepts.")
    return out


# -------------------------------------------------------------
# Questions
# -------------------------------------------------------------
def _valid_item(item: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(item, dict):
        return None
    prompt = str(item.get("prompt") or "").strip()[:1200]
    options = [o for o in (item.get("options") or []) if isinstance(o, dict) and _clean(o.get("text"), 300)]
    if len(prompt) < 12 or len(options) != 4:
        return None
    if sum(1 for o in options if o.get("is_correct") is True) != 1:
        return None
    if len({_norm(_clean(o.get("text"), 300)) for o in options}) != 4:
        return None
    difficulty = item.get("difficulty") if item.get("difficulty") in DIFFICULTIES else "medium"
    use = "practice" if item.get("use") == "practice" else "test"
    category = item.get("category") if item.get("category") in TEST_CATEGORIES else "concept_application"
    steps = [_clean(s, 300) for s in (item.get("solution_steps") or []) if _clean(s, 300)][:6]
    return {"use": use, "difficulty": difficulty, "category": category, "prompt": prompt, "options": options,
            "solution_steps": steps}


def _double_check(items: List[Dict[str, Any]], grade: int, subject: str) -> Optional[Dict[int, str]]:
    """Asks a fresh pass to solve each question blind. Returns {index: letter} or None if the check could not run."""
    lines = []
    for n, it in enumerate(items):
        lines.append(f"Question {n}: {it['prompt']}")
        lines.extend(f"  {letter}) {_clean(o.get('text'), 300)}" for letter, o in zip("ABCD", it["options"], strict=True))
    prompt = (
        f"You are checking Class {grade} {subject} multiple-choice questions before they are given to students. "
        "Solve each question carefully and independently, then give the letter of the single correct option. "
        "Answer NONE if no option is correct, MULTIPLE if more than one option is correct, and UNCLEAR if the "
        "question is ambiguous, missing information or factually wrong.\n\n" + "\n".join(lines)
    )
    try:
        parsed = _call("content_check", prompt, CHECK_SCHEMA, max_tokens=6000, temperature=0.0, thinking=2048)
    except AIUnavailable:
        return None
    result: Dict[int, str] = {}
    for a in parsed.get("answers") or []:
        if isinstance(a, dict) and isinstance(a.get("n"), int):
            result[a["n"]] = str(a.get("answer") or "").upper()
    return result


def _to_question(item: Dict[str, Any], concept: Dict[str, Any]) -> Question:
    practice = item["use"] == "practice"
    qid = f"{'q_prac' if practice else 'q_ai'}_{uuid.uuid4().hex[:10]}"
    code = re.sub(r"[^A-Z0-9]", "", concept["id"].upper())[:12]
    options = []
    for letter, o in zip("ABCD", item["options"], strict=True):
        correct = o.get("is_correct") is True
        category = None
        if not correct:
            raw = o.get("mistake_type")
            category = ErrorCategory(raw) if raw in ErrorCategory._value2member_map_ else ErrorCategory.MISCONCEPTION_REPRESENTATION
        options.append(QuestionOption(
            id=f"{qid}_{letter.lower()}", key=letter, text=_clean(o.get("text"), 300), is_correct=correct,
            error_category=category, error_code=None if correct else f"ERR_{category.value[:7]}_{code}",
            rationale=_clean(o.get("why"), 300) or None,
        ))
    difficulty = item["difficulty"]
    label = item["category"].replace("_", " ").title()
    return Question(
        id=qid, concept_id=concept["id"], concept_name=concept["name"], chapter_id=concept.get("chapter_id"),
        title=f"{concept['name']} — {'Practice' if practice else label} ({difficulty})",
        prompt=item["prompt"], options=options, difficulty=difficulty,
        category="practice" if practice else item["category"],
        benchmark_seconds=BENCHMARK_SECONDS[difficulty], solution_steps=item["solution_steps"],
    )


def write_questions(
    concept: Dict[str, Any], grade: int, subject: str, existing_prompts: List[str],
    test_count: int = 6, practice_count: int = 4,
) -> Tuple[List[Tuple[Question, bool]], Dict[str, int]]:
    """
    Writes questions for one concept. Returns ([(question, double_checked)], stats). Questions the second pass
    disagreed with are dropped; if the second pass could not run at all, everything comes back unchecked.
    """
    avoid = "\n".join(f"- {_clean(p, 160)}" for p in existing_prompts[:15]) or "- (none)"
    prompt = (
        f"You write assessment questions for Class {grade} {subject} students following the Indian NCERT syllabus.\n"
        f"Concept: {_clean(concept['name'], 120)}\n"
        f"What the student should be able to do: {_clean(concept.get('description'), 400)}\n\n"
        f"Write {test_count} questions with use=\"test\" and {practice_count} questions with use=\"practice\".\n"
        "Test questions: 2 easy, 2 medium, the rest hard; spread them over the categories basic_understanding, "
        "concept_application, conceptual_reasoning and higher_order_thinking.\n"
        f"Practice questions: one each of {', '.join(DIFFICULTIES[:practice_count])}.\n\n"
        "Rules for every question:\n"
        "- It tests the subject itself with concrete numbers, objects or situations - never ask about study habits "
        "or how to approach learning.\n"
        "- Exactly 4 options and exactly one is correct. Re-work the answer yourself before writing the options.\n"
        "- Each wrong option is the result of a specific, realistic student mistake; say which in 'why' and set "
        "mistake_type. For the correct option 'why' explains briefly why it is right.\n"
        "- All four options have similar length and form, so the answer cannot be guessed from its look.\n"
        "- Plain text only: write fractions as 3/4, powers as x^2, no LaTeX, no images or diagrams, no "
        "'all of the above' or 'none of the above'.\n"
        "- Language a student of this class can read easily; use Indian contexts and units where natural.\n"
        "- solution_steps: 2-4 short steps that reach the answer.\n"
        "Do not repeat these existing questions:\n" + avoid
    )
    parsed = _call("content_questions", prompt, QUESTIONS_SCHEMA, max_tokens=9000, temperature=0.6, thinking=0)

    seen = {_norm(p) for p in existing_prompts}
    items: List[Dict[str, Any]] = []
    returned = 0
    for raw in parsed.get("questions") or []:
        returned += 1
        item = _valid_item(raw)
        if item and _norm(item["prompt"]) not in seen:
            seen.add(_norm(item["prompt"]))
            random.shuffle(item["options"])  # the model tends to put the answer first
            items.append(item)
    stats = {"returned": returned, "malformed": returned - len(items), "rejected_by_check": 0, "unchecked": 0}
    if not items:
        raise AIUnavailable("The AI did not return any usable questions.")

    verdicts = _double_check(items, grade, subject)
    out: List[Tuple[Question, bool]] = []
    for n, item in enumerate(items):
        if verdicts is None:
            stats["unchecked"] += 1
            out.append((_to_question(item, concept), False))
            continue
        right = "ABCD"[next(i for i, o in enumerate(item["options"]) if o.get("is_correct") is True)]
        if verdicts.get(n) == right:
            out.append((_to_question(item, concept), True))
        else:
            stats["rejected_by_check"] += 1
    return out, stats
