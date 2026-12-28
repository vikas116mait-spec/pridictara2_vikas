"""The follow-up loop on a report finding: check, teach, try alone, think back, recheck a week later."""
from datetime import datetime, timedelta

import pytest

from app.core.database import SessionLocal
from app.models.db_models import FollowupDB
from app.services import activities as act

API = "/api/v1"
PVA = "perimeter_vs_area"


def _student_id(client, headers, role="student"):
    return client.get(f"{API}/auth/me", headers=headers[role]).json()["id"]


def _answer(client, headers, fid, item_id, **body):
    r = client.post(f"{API}/followups/{fid}/answer", json={"item_id": item_id, **body}, headers=headers["student"])
    return r


def test_the_content_is_complete_and_every_wrong_option_names_a_check():
    a = act.get(PVA)
    checks = {c["id"] for c in a["rubric"]}
    for stage in ("verify", "teach", "apply", "recheck"):
        block = a["stages"][stage]
        for item in block.get("items", []) + block.get("pool", []):
            assert sum(1 for o in item["options"] if o.get("correct")) == 1, item["id"]
            for o in item["options"]:
                assert o.get("correct") or set(o["fails"]) <= checks and o["fails"], (item["id"], o["id"])
                assert o["text"]["en"] and o["text"]["hi"]
            assert item["prompt"]["hi"]
    assert act.for_concept("PER-15") and not act.for_concept("FRC-01")


def test_no_mix_up_in_the_check_skips_the_lesson():
    a, now = act.get(PVA), datetime(2026, 1, 1)
    state = act.new_state()
    state = act.answer(a, state, "V1", option_id="a", explanation="around so add", now=now, seed="x")["state"]
    state = act.answer(a, state, "V2", option_id="a", now=now, seed="x")["state"]
    assert state["stage"] == "apply" and state["teach_skipped"]
    assert act.summary(a, state)["check_suggests"] == "not_seen"


def test_the_full_loop(client, headers):
    sid = _student_id(client, headers)
    staff, student = headers["teacher"], headers["student"]

    # Students cannot assign; staff can, and a second open one for the same activity is skipped.
    assert client.post(f"{API}/followups", json={"student_ids": [sid], "activity_id": PVA}, headers=student).status_code == 403
    r = client.post(f"{API}/followups", json={"student_ids": [sid], "activity_id": PVA, "concept_id": "PER-15"},
                    headers=staff)
    assert r.status_code == 200, r.text
    fid = r.json()["created"][0]
    again = client.post(f"{API}/followups", json={"student_ids": [sid], "activity_id": PVA}, headers=staff).json()
    assert again["created"] == [] and again["skipped"][0]["followup_id"] == fid

    # The student sees the first question without its answer key.
    loop = client.get(f"{API}/followups/{fid}", headers=student).json()["loop"]
    v1 = loop["stages"][0]["items"][0]
    assert loop["current_item_id"] == "V1" and "correct_option_id" not in v1 and "fails" not in v1
    # Another student cannot open it; the teacher cannot answer it.
    assert client.get(f"{API}/followups/{fid}", headers=headers["student2"]).status_code == 404
    assert client.post(f"{API}/followups/{fid}/answer", json={"item_id": "V1", "option_id": "a"},
                       headers=staff).status_code == 403
    # Only the current question can be answered.
    assert _answer(client, headers, fid, "A1", option_id="a").status_code == 409

    # Check: uses the area rule for the fence (fails measure and working), then gets the table top right.
    r = _answer(client, headers, fid, "V1", option_id="b", explanation="I multiplied 8 and 5")
    assert r.status_code == 200 and r.json()["feedback"]["correct"] is False
    r = _answer(client, headers, fid, "V2", option_id="a")
    detail = r.json()["followup"]
    assert detail["stage"] == "teach"
    assert detail["summary"]["verify"] == {"right": 1, "total": 2,
                                           "rubric": {"measure": False, "working": False, "unit": True}}
    assert detail["summary"]["check_suggests"] == "seen"

    # Lesson: a wrong first try gets a cue, the second try a solution; the hint is recorded as help.
    r = _answer(client, headers, fid, "T1", option_id="b")
    assert r.json()["feedback"].get("cue") and not r.json()["feedback"]["finished"]
    r = _answer(client, headers, fid, "T1", option_id="d")
    assert r.json()["feedback"]["finished"] and r.json()["feedback"]["solution"]
    r = _answer(client, headers, fid, "T2", option_id="a", used_hint=True)
    teach = r.json()["followup"]["summary"]["teach"]
    assert teach["after_solution"] == 1 and teach["after_hint"] == 1

    # Try alone, then think back.
    assert _answer(client, headers, fid, "A1", option_id="a", explanation="grass covers it").status_code == 200
    assert _answer(client, headers, fid, "R1", text="").status_code == 409
    r = _answer(client, headers, fid, "R1", text="Around means add, cover means multiply")
    detail = r.json()["followup"]
    assert detail["stage"] == "recheck" and detail["status"] == "waiting_week"
    assert detail["loop"]["current_item_id"] is None and detail["recheck_due_at"]

    # The recheck waits a week; the teacher can give a verdict meanwhile and open it early.
    recheck_id = SessionLocal().get(FollowupDB, fid).recheck_item_id
    assert _answer(client, headers, fid, recheck_id, option_id="a").status_code == 409
    queue = client.get(f"{API}/followups/queue", headers=staff).json()
    assert any(f["id"] == fid for f in queue["to_verdict"])
    r = client.post(f"{API}/followups/{fid}/review", json={"verdict": "confirmed", "note": "Mixed up at first"},
                    headers=staff)
    assert r.status_code == 200 and r.json()["verdict"] == "confirmed"
    r = client.post(f"{API}/followups/{fid}/unlock-recheck", headers=staff)
    assert r.json()["status"] == "recheck_ready"

    right = next(o["id"] for o in next(i for i in act.get(PVA)["stages"]["recheck"]["pool"] if i["id"] == recheck_id)["options"] if o.get("correct"))
    r = _answer(client, headers, fid, recheck_id, option_id=right, explanation="I checked whether it goes around")
    detail = r.json()["followup"]
    assert detail["status"] == "to_review" and detail["summary"]["outcome"] == "secure"
    assert detail["summary"]["recheck_early"] is True

    # The parent sees the summary but not the questions or the teacher's note.
    parent = client.get(f"{API}/followups/student/{sid}", headers=headers["parent"])
    assert parent.status_code == 200
    mine = next(f for f in parent.json() if f["id"] == fid)
    assert "verdict_note" not in mine and mine["summary"]["outcome"] == "secure"
    assert client.get(f"{API}/followups/{fid}", headers=headers["parent"]).json()["loop"] is None

    # The teacher can change the rubric and close the loop.
    r = client.post(f"{API}/followups/{fid}/review", json={"rubric": {"measure": True, "working": True, "unit": False},
                                                         "close": True}, headers=staff)
    assert r.json()["status"] == "closed" and r.json()["summary"]["outcome"] == "improving"
    assert client.post(f"{API}/followups/{fid}/review", json={"rubric": {"nope": True}}, headers=staff).status_code == 422


def test_the_queue_suggests_students_whose_report_shows_the_mix_up(client, headers):
    sid = _student_id(client, headers, "student2")
    db = SessionLocal()
    try:
        import uuid

        from app.models.db_models import AssessmentAttemptDB, DiagnosticReportDB

        attempt = AssessmentAttemptDB(id=str(uuid.uuid4()), user_id=sid)
        db.add(attempt)
        db.flush()
        db.add(DiagnosticReportDB(id=str(uuid.uuid4()), attempt_id=attempt.id, student_id=sid, grade_level=6, subject="Mathematics",
                                  diagnoses_matrix=[{"concept_id": "PER-15", "concept_name": "Independence",
                                                     "status": "weak", "score": 0.2}],
                                  created_at=datetime.utcnow() + timedelta(seconds=1)))
        db.commit()
    finally:
        db.close()
    q = client.get(f"{API}/followups/queue", headers=headers["teacher"]).json()
    hit = [n for n in q["needs_check"] if n["student_id"] == sid]
    assert hit and hit[0]["activity_id"] == PVA and hit[0]["concept_id"] == "PER-15"
    r = client.post(f"{API}/followups", json={"student_ids": [sid], "activity_id": PVA,
                                              "report_id": hit[0]["report_id"]}, headers=headers["teacher"])
    assert r.status_code == 200 and r.json()["created"]
    q = client.get(f"{API}/followups/queue", headers=headers["teacher"]).json()
    assert not [n for n in q["needs_check"] if n["student_id"] == sid]
    # The report page lists the follow-up for staff.
    report = client.get(f"{API}/report/{hit[0]['report_id']}", headers=headers["teacher"]).json()
    assert report["followups"] and report["followups"][0]["activity_id"] == PVA


@pytest.mark.parametrize("bad", [{"activity_id": "nope"}, {"concept_id": "FRC-01"}])
def test_bad_assignments_are_refused(client, headers, bad):
    sid = _student_id(client, headers, "student2")
    body = {"student_ids": [sid], "activity_id": PVA, **bad}
    assert client.post(f"{API}/followups", json=body, headers=headers["teacher"]).status_code in (404, 422)
