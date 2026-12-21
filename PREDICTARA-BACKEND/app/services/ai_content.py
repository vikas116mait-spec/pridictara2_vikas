"""
AI-assisted curriculum authoring: breaks a chapter into concepts and writes real multiple-choice questions.

Every generated question goes through a second, independent Gemini pass that solves it without seeing the answer
key. A question is kept as usable only when that pass lands on the same option; anything else is either dropped or
saved as 'needs_revision' so a teacher has to approve it before a student ever sees it.
"""

import logging
import random
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Tuple

from app.models.schemas import ErrorCategory, Question, QuestionOption
from app.services.answer_check import equivalent_options_problem
from app.services.gemini_service import gemini_service

logger = logging.getLogger("predictara.ai_content")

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


def _same_key(text: str) -> str:
    """
    Comparison key for questions and options. Signs, points and operators are kept: -3 and 3, 3.5 and 35,
    x + 1 and x - 1 are different answers.
    """
    text = re.sub(r"[\u2212\u2013\u2014]", "-", str(text or "").lower())
    return re.sub(r"\s+", " ", text).strip().rstrip(".?! ")


def _call(purpose: str, prompt: str, schema: dict, *, max_tokens: int, temperature: float, thinking: int,
          timeout: int = 90) -> Any:
    raw = gemini_service._generate(
        purpose, [{"text": prompt}], max_tokens=max_tokens, temperature=temperature, schema=schema,
        timeout=timeout, uncapped=True, thinking_budget=thinking,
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
    if len({_same_key(_clean(o.get("text"), 300)) for o in options}) != 4:
        return None
    # Two options that are the same answer (1/2 and 3/6) would mark a right answer wrong.
    if equivalent_options_problem(prompt, [_clean(o.get("text"), 300) for o in options]):
        return None
    difficulty = item.get("difficulty") if item.get("difficulty") in DIFFICULTIES else "medium"
    use = "practice" if item.get("use") == "practice" else "test"
    category = item.get("category") if item.get("category") in TEST_CATEGORIES else "concept_application"
    steps = [_clean(s, 300) for s in (item.get("solution_steps") or []) if _clean(s, 300)][:6]
    return {"use": use, "difficulty": difficulty, "category": category, "prompt": prompt, "options": options,
            "solution_steps": steps}


def _double_check(items: List[Dict[str, Any]], grade: int, subject: str, purpose: str = "content_check",
                  timeout: int = 90) -> Optional[Dict[int, str]]:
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
        parsed = _call(purpose, prompt, CHECK_SCHEMA, max_tokens=6000, temperature=0.0, thinking=2048, timeout=timeout)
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

    seen = {_same_key(p) for p in existing_prompts}
    items: List[Dict[str, Any]] = []
    returned = 0
    for raw in parsed.get("questions") or []:
        returned += 1
        item = _valid_item(raw)
        if item and _same_key(item["prompt"]) not in seen:
            seen.add(_same_key(item["prompt"]))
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


# -------------------------------------------------------------
# A new set of questions for one student's test
# -------------------------------------------------------------
FRESH_PREFIX = "q_new_"
# Batches are written side by side, which roughly halves the wait. Each one costs two calls (write + check).
FRESH_BATCHES = 2
# Measured: 25-31 s to write, 3-4 s to check. Together they must fit a 60-second request on serverless hosts.
FRESH_WRITE_TIMEOUT = 44
FRESH_CHECK_TIMEOUT = 13

_QUESTION_PROPS = QUESTIONS_SCHEMA["properties"]["questions"]["items"]["properties"]
FRESH_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "questions": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "slot": {"type": "INTEGER"},
                    **{k: _QUESTION_PROPS[k] for k in ("prompt", "options", "solution_steps")},
                },
                "required": ["slot", "prompt", "options", "solution_steps"],
            },
        }
    },
    "required": ["questions"],
}

_SETTINGS = (
    "a village market", "a school sports day", "a train journey", "a kitchen", "a farm", "a cricket match",
    "a library", "a festival", "a craft workshop", "a water tank", "a garden", "a bus depot", "a science fair",
    "a tailoring shop", "a picnic", "a building site",
)


def _fresh_batch(slots: List[Tuple[int, Dict[str, Any]]], grade: int, subject: str, avoid: List[str]) -> Dict[int, Question]:
    """Writes and checks one batch. Only questions the blind check agrees with are returned."""
    wanted = dict(slots)
    plan = "\n".join(
        f"Slot {n}: concept \"{_clean(s['concept']['name'], 120)}\" ({_clean(s['concept'].get('description'), 250)}); "
        f"kind {s['category']}; difficulty {s['difficulty']}"
        for n, s in slots
    )
    used = "\n".join(f"- {_clean(p, 140)}" for p in avoid[:40]) or "- (none)"
    prompt = (
        f"You write assessment questions for Class {grade} {subject} students following the Indian NCERT syllabus.\n"
        "Write exactly one new multiple-choice question for each slot below and return its slot number.\n"
        f"{plan}\n\n"
        "Rules for every question:\n"
        "- It tests the slot's concept with concrete numbers, objects or situations - never ask about study habits "
        "or how to approach learning.\n"
        "- Exactly 4 options and exactly one is correct. Re-work the answer yourself before writing the options.\n"
        "- Each wrong option is the result of a specific, realistic student mistake; say which in 'why' and set "
        "mistake_type. For the correct option 'why' explains briefly why it is right.\n"
        "- All four options have similar length and form, so the answer cannot be guessed from its look.\n"
        "- Plain text only: write fractions as 3/4, powers as x^2, no LaTeX, no images or diagrams, no "
        "'all of the above' or 'none of the above'.\n"
        "- Language a student of this class can read easily.\n"
        "- solution_steps: 2-4 short steps that reach the answer.\n"
        "This set is for one student and must differ from every other student's: choose unusual numbers, and where a "
        f"story helps use settings such as {', '.join(random.sample(_SETTINGS, 4))}.\n"
        "Do not repeat or lightly reword these questions, which were already used:\n" + used
    )
    parsed = _call("test_questions", prompt, FRESH_SCHEMA, max_tokens=9000, temperature=1.0, thinking=0,
                   timeout=FRESH_WRITE_TIMEOUT)
    seen = {_same_key(p) for p in avoid}
    items: Dict[int, Dict[str, Any]] = {}
    for raw in parsed.get("questions") or []:
        item = _valid_item(raw)
        n = raw.get("slot") if isinstance(raw, dict) else None
        if not item or n not in wanted or n in items or _same_key(item["prompt"]) in seen:
            continue
        seen.add(_same_key(item["prompt"]))
        random.shuffle(item["options"])
        items[n] = {**item, "use": "test", "category": wanted[n]["category"], "difficulty": wanted[n]["difficulty"]}
    if not items:
        return {}

    order = list(items)
    verdicts = _double_check([items[n] for n in order], grade, subject, "test_check", FRESH_CHECK_TIMEOUT)
    if verdicts is None:
        return {}  # nobody reviews these before the student sees them, so unchecked ones are never used
    out: Dict[int, Question] = {}
    for i, n in enumerate(order):
        right = "ABCD"[next(k for k, o in enumerate(items[n]["options"]) if o.get("is_correct") is True)]
        if verdicts.get(i) != right:
            continue
        q = _to_question(items[n], wanted[n]["concept"])
        new_id = FRESH_PREFIX + uuid.uuid4().hex[:12]
        out[n] = q.model_copy(update={
            "id": new_id,
            "options": [o.model_copy(update={"id": f"{new_id}_{o.key.lower()}"}) for o in q.options],
        })
    return out


def write_test(slots: List[Dict[str, Any]], grade: int, subject: str, avoid: List[str]) -> Dict[int, Question]:
    """
    Writes one new question per slot ({concept, category, difficulty}). Returns {slot index: question}; slots that
    could not be filled are missing and the caller uses saved questions for them. Never raises.
    """
    def run(batch: List[Tuple[int, Dict[str, Any]]]) -> Dict[int, Question]:
        try:
            return _fresh_batch(batch, grade, subject, avoid)
        except AIUnavailable as e:
            logger.warning("New test questions not written: %s", e)
        except Exception:
            logger.exception("New test questions failed")
        return {}

    numbered = list(enumerate(slots))
    size = -(-len(numbered) // FRESH_BATCHES) or 1
    batches = [numbered[i:i + size] for i in range(0, len(numbered), size)]
    out: Dict[int, Question] = {}
    seen: set = set()
    with ThreadPoolExecutor(max_workers=FRESH_BATCHES) as pool:
        for part in pool.map(run, batches):
            for n, q in part.items():
                if _same_key(q.prompt) not in seen:  # both batches may have had the same idea
                    seen.add(_same_key(q.prompt))
                    out[n] = q
    return out
