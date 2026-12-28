"""Who can see which student's data, and staff-only endpoints."""

import pytest

from tests.conftest import API, full_question


@pytest.fixture(scope="module")
def student_report(client, headers):
    qs = full_question(client, headers)
    evidence = [
        {"question_id": q["id"], "selected_option_id": next(o for o in q["options"] if not o["is_correct"])["id"],
         "time_spent_seconds": 20}
        for q in qs
    ]
    r = client.post(f"{API}/pipeline/evaluate", json={"evidence_list": evidence}, headers=headers["student"])
    assert r.status_code == 200
    return r.json()


def test_pending_report_text_hidden_until_approved(client, headers, student_report):
    for role in ("student", "parent"):
        body = client.get(f"{API}/report/{student_report['report_id']}", headers=headers[role]).json()
        assert body["awaiting_review"] is True
        assert body["student_report"] is None and body["parent_report"] is None
        # The diagnosis itself is still visible.
        assert body["diagnoses_matrix"]
    staff = client.get(f"{API}/report/{student_report['report_id']}", headers=headers["teacher"]).json()
    assert staff["student_report"] and staff["teacher_report"]
    r = client.post(f"{API}/moderator/approve/{student_report['report_id']}", json={"teacher_remarks": "ok"},
                    headers=headers["teacher"])
    assert r.status_code == 200


def test_owner_can_view_report_without_staff_sections(client, headers, student_report):
    r = client.get(f"{API}/report/{student_report['report_id']}", headers=headers["student"])
    assert r.status_code == 200
    body = r.json()
    assert body["student_report"]
    assert body["teacher_report"] is None and body["admin_summary"] is None and body["parent_report"] is None


def test_linked_parent_sees_parent_brief(client, headers, student_report):
    body = client.get(f"{API}/report/{student_report['report_id']}", headers=headers["parent"]).json()
    assert body["parent_report"]
    assert body["teacher_report"] is None


def test_other_student_cannot_view(client, headers, student_report, tokens):
    sid = tokens["student"]["id"]
    for path in (f"/report/{student_report['report_id']}", f"/report/latest/{sid}", f"/user/{sid}/history",
                 f"/student/dashboard/{sid}", f"/modules/catalog?user_id={sid}"):
        assert client.get(f"{API}{path}", headers=headers["student2"]).status_code == 404, path


def test_unlinked_parent_cannot_view(client, headers, tokens):
    sid = tokens["student2"]["id"]
    assert client.get(f"{API}/student/dashboard/{sid}", headers=headers["parent"]).status_code == 404


def test_teacher_can_view_enrolled_student(client, headers, student_report, tokens):
    sid = tokens["student"]["id"]
    assert client.get(f"{API}/student/dashboard/{sid}", headers=headers["teacher"]).status_code == 200
    body = client.get(f"{API}/report/latest/{sid}", headers=headers["teacher"]).json()
    assert body["teacher_report"]


def test_report_lookup_never_falls_back_to_another_report(client, headers, tokens):
    assert client.get(f"{API}/report/does-not-exist", headers=headers["teacher"]).status_code == 404
    assert client.get(f"{API}/report/latest/no-such-student", headers=headers["teacher"]).status_code == 404


def test_parent_children(client, headers, tokens):
    kids = client.get(f"{API}/parent/children", headers=headers["parent"]).json()
    assert [k["id"] for k in kids] == [tokens["student"]["id"]]


def test_parent_links_admin_only(client, headers, tokens):
    payload = {"parent_id": tokens["parent"]["id"], "student_id": tokens["student2"]["id"]}
    assert client.post(f"{API}/auth/parent-links", json=payload, headers=headers["teacher"]).status_code == 403
    r = client.post(f"{API}/auth/parent-links", json=payload, headers=headers["admin"])
    assert r.status_code == 201
    assert client.get(f"{API}/student/dashboard/{tokens['student2']['id']}", headers=headers["parent"]).status_code == 200
    assert client.delete(f"{API}/auth/parent-links/{r.json()['id']}", headers=headers["admin"]).status_code == 200
    assert client.get(f"{API}/student/dashboard/{tokens['student2']['id']}", headers=headers["parent"]).status_code == 404
    # Wrong roles are rejected.
    bad = {"parent_id": tokens["student"]["id"], "student_id": tokens["student2"]["id"]}
    assert client.post(f"{API}/auth/parent-links", json=bad, headers=headers["admin"]).status_code == 400


STAFF_GETS = ["/moderator/queue", "/moderator/settings", "/teacher/analytics", "/teacher/interventions",
              "/knowledge-graph/export"]
ADMIN_GETS = ["/auth/users", "/ai/usage-stats", "/auth/parent-links"]


@pytest.mark.parametrize("path", STAFF_GETS)
def test_staff_only_endpoints(client, headers, path):
    assert client.get(f"{API}{path}", headers=headers["student"]).status_code == 403
    assert client.get(f"{API}{path}", headers=headers["parent"]).status_code == 403
    assert client.get(f"{API}{path}", headers=headers["teacher"]).status_code == 200


@pytest.mark.parametrize("path", ADMIN_GETS)
def test_admin_only_endpoints(client, headers, path):
    assert client.get(f"{API}{path}", headers=headers["teacher"]).status_code == 403
    assert client.get(f"{API}{path}", headers=headers["admin"]).status_code == 200


def test_curriculum_writes_need_staff(client, headers):
    r = client.post(f"{API}/knowledge-graph/edge/create", json={"source_id": "PAT-01", "target_id": "PAT-03"},
                    headers=headers["student"])
    assert r.status_code == 403
    assert client.delete(f"{API}/knowledge-graph/record/PAT-01", headers=headers["student"]).status_code == 403
