"""'I'm not sure', hints in tests, the practice routine (hint -> retry -> solution -> fresh question) and the help record."""

from app.services.question_bank import UNSURE
from tests.conftest import full_question

API = "/api/v1"


def test_unsure_and_hints_are_kept_apart_from_wrong_answers(client, headers):
    qs = full_question(client, headers)
    evidence = []
    for n, q in enumerate(qs):
        e = {"question_id": q["id"], "selected_option_id": q["correct_option_id"], "time_spent_seconds": 40}
        if n == 0:
            e["selected_option_id"] = UNSURE
        if n == 1:
            e["hint_used"] = True
        evidence.append(e)
    r = client.post(f"{API}/pipeline/evaluate", json={"evidence_list": evidence}, headers=headers["student2"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["evidence_summary"]["unsure_count"] == 1 and body["evidence_summary"]["hint_count"] == 1
    assert body["evidence_summary"]["correct_answers"] == len(qs) - 1
    assert not body["evidence_summary"]["error_distribution"]  # "not sure" is not a mistake type

    report = client.get(f"{API}/report/{body['report_id']}", headers=headers["student2"]).json()
    items = {g["question_id"]: g for g in report["graded_items"]}
    assert items[qs[0]["id"]]["unsure"] and items[qs[0]["id"]]["selected_text"] == "I'm not sure"
    assert items[qs[1]["id"]]["hint_used"] and items[qs[1]["id"]]["is_correct"]
    help_used = report["cognitive_profile"]["help"]
    assert help_used == {"on_own": len(qs) - 2, "with_hint": 1, "hints": 1, "unsure": 1}


def _practice_question(client, headers):
    catalog = client.get(f"{API}/modules/catalog", params={"concept_ids": "equivalent_fractions"},
                         headers=headers["student2"]).json()
    q = catalog["modules"][0]["practice_questions"][0]
    key = client.get(f"{API}/practice/question/{q['id']}", params={"include_answers": True},
                     headers=headers["teacher"]).json()
    return q, key["correct_option_id"]


def test_practice_routine_and_help_record(client, headers):
    q, right = _practice_question(client, headers)
    wrong = next(o["id"] for o in q["options"] if o["id"] != right)
    base = {"module_id": "mod_equivalent_fractions", "concept_id": "x", "question_id": q["id"]}

    hint = client.post(f"{API}/practice/hint", json={"question_id": q["id"]}, headers=headers["student2"])
    assert hint.status_code == 200 and hint.json()["first_step"]
    assert client.post(f"{API}/practice/attempt", json={**base, "selected_option_id": UNSURE},
                       headers=headers["student2"]).status_code == 422

    first = client.post(f"{API}/practice/attempt", json={**base, "selected_option_id": wrong},
                        headers=headers["student2"]).json()
    assert first["can_retry"] and first["correct_option_id"] is None
    second = client.post(f"{API}/practice/attempt", json={**base, "selected_option_id": wrong, "try_number": 2},
                         headers=headers["student2"]).json()
    assert not second["can_retry"] and second["correct_option_id"] == right

    # After the solution: a fresh question on the same topic, if the topic has one.
    similar = client.get(f"{API}/practice/similar/{q['id']}", headers=headers["student2"])
    assert similar.status_code in (200, 404)
    if similar.status_code == 200:
        assert similar.json()["id"] != q["id"] and "correct_option_id" not in similar.json()

    ok = client.post(f"{API}/practice/attempt", json={**base, "selected_option_id": right, "help": "hint"},
                     headers=headers["student2"]).json()
    assert ok["is_correct"] and ok["help_level"] == "after_hint"
    ok = client.post(f"{API}/practice/attempt", json={**base, "selected_option_id": right},
                     headers=headers["student2"]).json()
    assert ok["help_level"] == "on_own"

    catalog = client.get(f"{API}/modules/catalog", params={"concept_ids": "equivalent_fractions"},
                         headers=headers["student2"]).json()
    record = catalog["modules"][0]["help_record"]
    assert record["on_own"] >= 1 and record["after_hint"] >= 1 and record["last_on_own"]
    me = client.get(f"{API}/auth/me", headers=headers["student2"]).json()["id"]
    stats = client.get(f"{API}/student/dashboard/{me}", headers=headers["student2"]).json()["practice_stats"]
    assert stats["right_on_own"] >= 1 and stats["right_after_hint"] >= 1
