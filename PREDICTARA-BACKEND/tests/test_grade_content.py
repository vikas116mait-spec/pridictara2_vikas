"""Class 6 and 7 Mathematics and Science content: curriculum files, the old/new Class 7 book, moving questions."""

import contextlib
import io
import json
import sys

from app.core.database import SessionLocal
from app.core.init_db import load_curriculum_files
from app.models.db_models import ChapterDB, CurriculumRecordDB, QuestionDB
from scripts import check_curriculum
from scripts import load_sample_questions as loader

API = "/api/v1"
NEW_G7_MATHS = ["CH01_LNA7", "CH02_AEX7", "CH03_DEC7", "CH04_LTR7", "CH05_PIL7", "CH06_NPL7", "CH07_TTL7",
                "CH08_WFR7", "CH09_GTW7", "CH10_OPI7", "CH11_FCG7", "CH12_MDC7", "CH13_CTD7", "CH14_CTL7", "CH15_FUN7"]
G7_SCIENCE = ["CH01_ESC7", "CH02_ABN7", "CH03_ELC7", "CH04_MET7", "CH05_CHG7", "CH06_ADO7", "CH07_HEA7",
              "CH08_TIM7", "CH09_LPA7", "CH10_LPP7", "CH11_LGT7", "CH12_EMS7"]


def test_content_files_pass_the_checker():
    with contextlib.redirect_stdout(io.StringIO()) as out:
        code = check_curriculum.main(set())
    assert code == 0, out.getvalue()


def test_class7_maths_lists_the_new_book_first(client, headers):
    r = client.get(f"{API}/onboarding/options", params={"grade": 7, "subject": "Mathematics"},
                   headers=headers["student"])
    assert r.status_code == 200
    chapters = r.json()["chapters"]
    ids = [c["id"] for c in chapters]
    assert ids[:15] == NEW_G7_MATHS
    old = [c for c in chapters if c["name"].endswith("(old book)")]
    assert len(old) == 13 and chapters.index(old[0]) > 14
    assert old[-1]["id"] == "CH13_VSS7" and old[-1]["name"] == "Visualising Solid Shapes (old book)"
    assert {t["chapter_id"] for t in r.json()["topics"]} >= set(NEW_G7_MATHS)


def test_class7_science_is_offered(client, headers):
    r = client.get(f"{API}/curriculum/classes-and-subjects", headers=headers["student"])
    grade7 = next(c for c in r.json()["classes"] if c["class_level"] == 7)
    assert "Science" in grade7["subjects"]
    r = client.get(f"{API}/onboarding/options", params={"grade": 7, "subject": "Science"}, headers=headers["student"])
    assert [c["id"] for c in r.json()["chapters"]] == G7_SCIENCE
    assert r.json()["curriculum"]["curriculum_name"].startswith("Curiosity")


def test_placeholder_topics_are_replaced(client):
    with SessionLocal() as db:
        for cid in ("INT7-01", "SCI6-01"):
            rec = db.get(CurriculumRecordDB, cid)
            assert rec is not None and not rec.name.startswith("Introduction to "), cid
        assert db.get(ChapterDB, "CH01_INT7").name == "Integers (old book)"
        # every topic in the files is in the database, in the chapter its prefix names
        for book in load_curriculum_files():
            for item in book["records"]:
                if item["record_type"] == "concept":
                    rec = db.get(CurriculumRecordDB, item["id"])
                    assert rec is not None and rec.chapter_id is not None, item["id"]


def test_loader_moves_a_question_to_its_new_topic(client, tmp_path):
    source = loader.DATA_DIR / "CH01_INT7.jsonl"
    first = json.loads(source.read_text(encoding="utf-8").splitlines()[0])
    with SessionLocal() as db:
        row = db.query(QuestionDB).filter(QuestionDB.prompt == first["q"], QuestionDB.id.like("q_smp_%")).one()
        qid, before = row.id, row.concept_id
    target = "INT7-02" if before != "INT7-02" else "INT7-03"

    def run(concept):
        (tmp_path / "CH01_INT7.jsonl").write_text(json.dumps({**first, "c": concept}) + "\n", encoding="utf-8")
        argv, sys.argv = sys.argv, ["load_sample_questions", "--dir", str(tmp_path)]
        try:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                assert loader.main() == 0
        finally:
            sys.argv = argv
        return out.getvalue()

    try:
        assert "moved to a new topic 1" in run(target)
        with SessionLocal() as db:
            row = db.get(QuestionDB, qid)
            assert row.concept_id == target and db.query(QuestionDB).filter(QuestionDB.prompt == first["q"]).count() == 1
    finally:
        run(before)
    with SessionLocal() as db:
        assert db.get(QuestionDB, qid).concept_id == before


def test_the_same_question_text_twice_is_loaded_once_and_never_moves(client, tmp_path):
    import uuid

    from app.services import sample_bank

    text = f"How many corners does a triangle have? ({uuid.uuid4().hex[:6]})"

    def line(concept):
        return json.dumps({"c": concept, "u": "t", "d": "easy", "k": "basic_understanding", "q": text,
                           "o": ["3", "4", "2", "6"], "m": ["C", "C", "C"], "w": ["counts one more", "one fewer", "doubles"],
                           "s": ["A triangle has three sides.", "It has three corners."]})
    (tmp_path / "a.jsonl").write_text(line("SYM-06") + "\n" + line("SYM7-02") + "\n")
    with SessionLocal() as db:
        for expected_added in (1, 0):
            result = sample_bank.load(db, tmp_path)
            db.commit()
            assert result["added"] == expected_added and result["moved"] == 0
            assert len(result["problems"]) == 1 and "same question text as a.jsonl:1" in result["problems"][0]
        rows = db.query(QuestionDB).filter(QuestionDB.prompt == text).all()
        assert [r.concept_id for r in rows] == ["SYM-06"]
        for r in rows:
            db.query(CurriculumRecordDB).filter(
                CurriculumRecordDB.id == f"AS-SMP-{r.id[len(sample_bank.ID_PREFIX):].upper()}").delete()
            db.delete(r)
        db.commit()
