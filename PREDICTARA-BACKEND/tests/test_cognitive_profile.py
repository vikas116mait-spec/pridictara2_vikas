"""The learning profile on a report: thinking levels, speed, self-checking, focus and mistake types."""

from app.services.cognitive import cognitive_profile, speed_of
from tests.conftest import full_question

API = "/api/v1"


def item(right, seconds, *, cat="concept_application", diff="medium", first_right=None, mistake=None, changes=0):
    return {"is_correct": right, "time_spent_seconds": seconds, "category": cat, "difficulty": diff,
            "benchmark_seconds": 100, "first_attempt_correct": right if first_right is None else first_right,
            "answer_changes": changes, "mistake_type": None if right else mistake}


def test_speed_buckets():
    assert speed_of(item(True, 60)) == "fluent"
    assert speed_of(item(True, 160)) == "careful"
    assert speed_of(item(False, 20)) == "hasty"
    assert speed_of(item(False, 90)) == "stuck"
    assert speed_of(item(True, 0)) is None


def test_profile_counts_everything():
    items = (
        [item(True, 50, cat="basic_understanding", diff="easy")] * 4
        + [item(False, 10, cat="higher_order_thinking", diff="hard", mistake="IMPULSIVE_GUESS")] * 3
        + [item(True, 80, cat="prerequisite_understanding", diff="easy", first_right=False, changes=1)]
        + [item(False, 120, mistake="CALCULATION_ARITHMETIC", first_right=True, changes=2)] * 2
    )
    p = cognitive_profile(items, [{"report_id": "r1", "date": None, "accuracy": 0.4, "is_current": True}])
    levels = {t["key"]: (t["right"], t["total"]) for t in p["thinking"]}
    assert levels == {"prerequisite_understanding": (1, 1), "basic_understanding": (4, 4),
                      "concept_application": (0, 2), "higher_order_thinking": (0, 3)}
    assert [d["key"] for d in p["difficulty"]] == ["easy", "medium", "hard"]
    assert p["speed"] == {"fluent": 5, "careful": 0, "hasty": 3, "stuck": 2}
    assert p["self_check"] == {"changed": 3, "to_correct": 1, "to_incorrect": 2, "no_effect": 0}
    assert p["focus"]["first_half"] == 0.8 and p["focus"]["second_half"] == 0.2
    assert p["mistakes"] == {"IMPULSIVE_GUESS": 3, "CALCULATION_ARITHMETIC": 2}
    assert p["foundations"] == {"right": 1, "total": 1} and p["on_level"] == {"right": 4, "total": 9}
    assert len(p["history"]) == 1
    assert cognitive_profile([]) == {}


def test_report_carries_the_profile(client, headers):
    qs = full_question(client, headers)
    evidence = [{"question_id": q["id"], "selected_option_id": q["options"][0]["id"],
                 "time_spent_seconds": 40 + 10 * n, "answer_changes": 0} for n, q in enumerate(qs)]
    r = client.post(f"{API}/pipeline/evaluate", json={"evidence_list": evidence}, headers=headers["student"])
    assert r.status_code == 200, r.text
    report = client.get(f"{API}/report/{r.json()['report_id']}", headers=headers["student"]).json()
    p = report["cognitive_profile"]
    assert sum(p["speed"].values()) == len(evidence)
    assert p["history"][-1]["is_current"] is True
    assert {"thinking", "difficulty", "pace", "self_check", "mistakes"} <= set(p)
