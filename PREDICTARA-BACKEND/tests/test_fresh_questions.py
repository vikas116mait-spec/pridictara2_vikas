"""Every test gets its own new questions from Gemini (faked here), with saved questions as the fallback."""

import itertools
import json
import re
import threading

import pytest

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.db_models import AssessmentSessionDB, QuestionDB
from app.services import diagnostic_generator
from app.services.gemini_service import gemini_service

API = "/api/v1"
CHAPTER = "CH07_FRC"
# Shared by all tests: numbers already used in an earlier test's session would be rejected as repeats.
_numbers = itertools.count(1000)


@pytest.fixture
def writer(monkeypatch):
    """Writes 'What is a x b?' for each requested slot; the checker really multiplies."""
    state = {"calls": [], "prompts": [], "check": True, "write": True, "wrong_slots": set(), "repeat": None,
             "bad_answer_slots": set()}
    lock = threading.Lock()

    def generate(purpose, parts, **kwargs):
        text = parts[0]["text"]
        with lock:
            state["calls"].append(purpose)
            state["prompts"].append(text)
        if purpose == "test_questions":
            if not state["write"]:
                return None
            out = []
            for slot in map(int, re.findall(r"^Slot (\d+):", text, re.M)):
                with lock:
                    a = state["repeat"] or next(_numbers)
                prompt = f"What is {a} x 7?"
                right, wrong = str(a * 7), str(a * 7 + 1)
                if slot in state["wrong_slots"]:
                    right, wrong = wrong, right
                answer = str(a * 7 + 3) if slot in state["bad_answer_slots"] else right
                out.append({"slot": slot, "prompt": prompt, "working": f"{a} x 7 = {answer}", "answer": answer,
                            "solution_steps": ["Multiply."], "options": [
                    {"text": right, "is_correct": True, "why": "Product."},
                    {"text": wrong, "is_correct": False, "why": "Slip."},
                    {"text": str(a * 7 + 10), "is_correct": False, "why": "Carry."},
                    {"text": str(a + 7), "is_correct": False, "why": "Added."},
                ]})
            return json.dumps({"questions": out})
        if purpose == "test_check":
            if not state["check"]:
                return None
            answers = []
            for block in re.split(r"^Question ", text, flags=re.M)[1:]:
                n, a = re.match(r"(\d+): What is (\d+) x 7", block).groups()
                letter = re.search(rf"^\s*([A-D])\) {int(a) * 7}$", block, re.M).group(1)
                answers.append({"n": int(n), "answer": letter})
            return json.dumps({"answers": answers})
        return None

    monkeypatch.setattr(gemini_service, "api_key", "fake")
    monkeypatch.setattr(gemini_service, "_generate", generate)
    diagnostic_generator.fresh_test_limiter.clear()
    yield state
    diagnostic_generator.fresh_test_limiter.clear()


def _start(client, h, **params):
    r = client.get(f"{API}/diagnostic/generate", params={"chapter_id": CHAPTER, **params}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _new(gen):
    return [q for q in gen["questions"] if q["id"].startswith("q_new_")]


def test_every_student_and_every_attempt_gets_different_questions(client, headers, writer):
    gens = [_start(client, headers["student"]), _start(client, headers["student2"]), _start(client, headers["student"])]
    for g in gens:
        assert g["total_questions"] == g["new_questions"] == len(_new(g)) == 20
        assert g["blueprint"] == {"basic_understanding": 5, "concept_application": 5, "conceptual_reasoning": 4,
                                  "prerequisite_understanding": 4, "higher_order_thinking": 2}
        assert all("is_correct" not in o for q in g["questions"] for o in q["options"])
    prompts = [q["prompt"] for g in gens for q in g["questions"]]
    assert len(set(prompts)) == 60
    assert writer["calls"].count("test_questions") == 6 and writer["calls"].count("test_check") == 6
    # The second student's request tells Gemini what the first one was asked.
    later = [p for p in writer["prompts"] if p.startswith("You are an experienced")][2]
    assert gens[0]["questions"][0]["prompt"] in later


def test_new_questions_are_graded_and_not_added_to_the_bank(client, headers, writer):
    gen = _start(client, headers["student"])
    db = SessionLocal()
    stored = db.query(AssessmentSessionDB).filter_by(id=gen["session_id"]).first().questions
    assert db.query(QuestionDB).filter(QuestionDB.id.like("q_new_%")).count() == 0
    db.close()
    evidence = [{"question_id": q["id"], "selected_option_id": next(o["id"] for o in q["options"] if o["is_correct"]),
                 "time_spent_seconds": 30} for q in stored]
    r = client.post(f"{API}/pipeline/evaluate", headers=headers["student"], json={
        "student_id": "ignored", "session_id": gen["session_id"], "evidence_list": evidence})
    assert r.status_code == 200, r.text
    assert all(i["is_correct"] for i in r.json()["graded_items"])


def test_wrong_answer_keys_never_reach_the_student(client, headers, writer):
    writer["wrong_slots"] = {0, 12}
    gen = _start(client, headers["student"])
    assert gen["new_questions"] == len(_new(gen)) == 18


@pytest.mark.parametrize("broken", ["write", "check"])
def test_saved_questions_are_used_when_gemini_fails(client, headers, writer, broken):
    writer[broken] = False
    gen = _start(client, headers["student"])
    assert gen["new_questions"] == 0 and gen["total_questions"] >= 15


def test_repeated_question_is_used_once(client, headers, writer):
    writer["repeat"] = 901
    assert len(_new(_start(client, headers["student"]))) == 1  # once within a test
    assert len(_new(_start(client, headers["student2"]))) == 0  # and never again for someone else


def test_adaptive_test_uses_new_questions(client, headers, writer):
    r = client.post(f"{API}/diagnostic/adaptive/start", headers=headers["student"], json={"chapter_id": CHAPTER})
    assert r.status_code == 200, r.text
    assert r.json()["question"]["id"].startswith("q_new_")


def test_hourly_limit_and_off_switch(client, headers, writer, monkeypatch):
    for _ in range(settings.AI_FRESH_TESTS_PER_HOUR):
        assert _start(client, headers["student"])["new_questions"] == 20
    assert _start(client, headers["student"])["new_questions"] == 0
    assert _start(client, headers["student2"])["new_questions"] == 20
    monkeypatch.setattr(settings, "AI_FRESH_QUESTIONS", False)
    assert _start(client, headers["teacher"])["new_questions"] == 0


def test_a_question_whose_own_working_disagrees_with_its_key_is_dropped(client, headers, writer):
    """The writer solves its question first; if that answer isn't the option it marked correct, the key is suspect."""
    writer["bad_answer_slots"] = {0, 1, 2}
    gen = _start(client, headers["student"])
    assert gen["new_questions"] == len(_new(gen)) == 17  # the three suspect slots fell back to saved questions


def test_the_prompt_explains_each_slot_and_uses_known_mistakes(client, writer):
    from app.services.ai_content import build_test_prompt

    concept = {"id": "FRC-09", "name": "Equivalent fractions", "description": "find fractions equal to a given one"}
    slot = {"concept": concept, "category": "conceptual_reasoning", "difficulty": "hard",
            "misconceptions": ["Adds the same number to top and bottom"], "student_note": "found this topic hard last time"}
    text = build_test_prompt([(0, slot)], 6, "Mathematics", ["What is 3 x 7?"])
    assert 'Slot 0: topic "Equivalent fractions"' in text
    assert "spot the mistake" in text and "three or more steps" in text  # kind and difficulty are spelled out
    assert "Adds the same number to top and bottom" in text and "found this topic hard" in text
    assert "What is 3 x 7?" in text  # recent questions are listed so they are not repeated
    assert "2. working" in text and "3. answer" in text  # solve first, then write the options
