"""Family codes (parents link themselves), bulk import from Excel/CSV, and the Hindi language switch."""

import io
import random
import re
import string
import uuid
import zipfile

import pytest

from app.api import family as family_api
from app.core.database import SessionLocal
from app.core.rate_limit import SharedSlidingWindowLimiter
from app.core.security import hash_password
from app.models.db_models import ClassDB, ClassMemberDB, ContactChannelDB, ParentStudentLinkDB, SchoolDB, UserDB
from app.services import family
from tests.conftest import API, DEMO_PASSWORD, login


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _student(client, name):
    r = client.post(f"{API}/auth/register", json={"email": f"fam_{uuid.uuid4().hex[:8]}@example.com",
                                                     "password": "a-good-passphrase", "full_name": name,
                                                     "school_code": "DEMO_SCH_01"})
    assert r.status_code == 201, r.text
    return r.json()["id"], _h(r.json()["token"])


def _parent_signup(client, code, name="Kavita Rao"):
    return client.post(f"{API}/auth/register", json={"email": f"par_{uuid.uuid4().hex[:8]}@example.com",
                                                        "password": "a-good-passphrase", "full_name": name,
                                                        "family_code": code})


@pytest.fixture(autouse=True)
def fresh_limiter(monkeypatch):
    # The test client always has the same address: give every test its own wrong-code counter.
    monkeypatch.setattr(family, "wrong_code_limiter", SharedSlidingWindowLimiter(f"fc_{uuid.uuid4().hex[:6]}", 10, 3600))


# -------------------------------------------------------------
# Family codes
# -------------------------------------------------------------
def test_student_and_staff_see_the_family_code_but_parents_and_other_schools_do_not(client, headers):
    sid, sh = _student(client, "Ira Menon")
    from tests.conftest import enrol_in_maths
    enrol_in_maths(sid)
    mine = client.get(f"{API}/family/code/{sid}", headers=sh).json()
    assert len(mine["code"]) == 9 and mine["code"][4] == "-" and mine["parents"] == []
    assert client.get(f"{API}/family/code/{sid}", headers=headers["teacher"]).json()["code"] == mine["code"]  # stable
    other_id, other_h = _student(client, "Someone Else")
    assert client.get(f"{API}/family/code/{sid}", headers=other_h).status_code == 404
    assert client.get(f"{API}/family/code/{sid}", headers=headers["parent"]).status_code == 404

    db = SessionLocal()
    school = SchoolDB(id=f"sch_{uuid.uuid4().hex[:6]}", name="Far School", code=f"FAR{uuid.uuid4().hex[:4].upper()}")
    db.add(school)
    email = f"farfam_{uuid.uuid4().hex[:6]}@example.com"
    db.add(UserDB(id=f"usr_{uuid.uuid4().hex[:10]}", email=email, full_name="Far Teacher", role="TEACHER",
                  school_id=school.id, password_hash=hash_password("far-pass-1234")))
    db.commit()
    db.close()
    far = _h(login(client, email, "far-pass-1234")["token"])
    assert client.get(f"{API}/family/code/{sid}", headers=far).status_code == 404


def test_parent_signs_up_with_the_code_and_is_linked_to_that_child(client):
    sid, sh = _student(client, "Rohan Verma")
    code = client.get(f"{API}/family/code/{sid}", headers=sh).json()["code"]
    # Typed loosely: lower case, a space instead of the dash.
    loose = code.lower().replace("-", " ")
    assert client.post(f"{API}/family/check", json={"code": loose}).json() == {"student_name": "Rohan V."}
    r = _parent_signup(client, loose)
    assert r.status_code == 201, r.text
    parent = r.json()
    assert parent["role"] == "PARENT"
    children = client.get(f"{API}/parent/children", headers=_h(parent["token"])).json()
    assert [c["id"] for c in children] == [sid]
    # The parent can now open the child's progress and conversation, nothing else.
    assert client.get(f"{API}/analytics/student/{sid}/progress", headers=_h(parent["token"])).status_code == 200
    assert client.get(f"{API}/messages/thread/{sid}", headers=_h(parent["token"])).status_code == 200
    other_id, _ = _student(client, "Not Theirs")
    assert client.get(f"{API}/analytics/student/{other_id}/progress", headers=_h(parent["token"])).status_code in (403, 404)
    # The student sees who is linked.
    assert [p["full_name"] for p in client.get(f"{API}/family/code/{sid}", headers=sh).json()["parents"]] == ["Kavita Rao"]


def test_wrong_codes_are_refused_and_then_throttled(client, monkeypatch):
    monkeypatch.setattr(family, "wrong_code_limiter", SharedSlidingWindowLimiter(f"fc_{uuid.uuid4().hex[:6]}", 2, 3600))
    assert _parent_signup(client, "ABCD-EFGH").status_code == 404
    assert client.post(f"{API}/family/check", json={"code": "ZZZZ-ZZZZ"}).status_code == 404
    r = client.post(f"{API}/family/check", json={"code": "ZZZZ-ZZZY"})
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0
    assert _parent_signup(client, "ZZZZ-ZZZY").status_code == 429


def test_new_code_stops_the_old_one_and_keeps_parents_linked(client, headers):
    sid, sh = _student(client, "Meera Iyer")
    from tests.conftest import enrol_in_maths
    enrol_in_maths(sid)
    old = client.get(f"{API}/family/code/{sid}", headers=sh).json()["code"]
    assert _parent_signup(client, old).status_code == 201
    assert client.post(f"{API}/family/code/{sid}/reset", headers=sh).status_code == 403  # students ask a teacher
    new = client.post(f"{API}/family/code/{sid}/reset", headers=headers["teacher"]).json()
    assert new["code"] != old and len(new["parents"]) == 1
    assert _parent_signup(client, old).status_code == 404
    assert _parent_signup(client, new["code"]).status_code == 201


def test_existing_parent_adds_a_child_and_the_parent_limit_holds(client, headers, monkeypatch):
    sid, sh = _student(client, "Kabir Das")
    code = client.get(f"{API}/family/code/{sid}", headers=sh).json()["code"]
    r = client.post(f"{API}/parent/link-child", headers=headers["parent"], json={"code": code})
    assert r.status_code == 201 and "Kabir Das" in r.json()["message"]
    again = client.post(f"{API}/parent/link-child", headers=headers["parent"], json={"code": code})
    assert "already linked" in again.json()["message"]
    assert client.post(f"{API}/parent/link-child", headers=sh, json={"code": code}).status_code == 403
    monkeypatch.setattr(family, "MAX_PARENTS", 1)
    assert _parent_signup(client, code).status_code == 409
    assert client.post(f"{API}/family/check", json={"code": code}).status_code == 409


def test_parent_signup_with_a_code_works_even_when_open_signup_is_off(client, monkeypatch):
    sid, sh = _student(client, "Tara Singh")
    code = client.get(f"{API}/family/code/{sid}", headers=sh).json()["code"]
    from app.core.config import settings

    monkeypatch.setattr(settings, "ALLOW_SELF_REGISTRATION", False)
    assert client.post(f"{API}/auth/register", json={"email": f"x_{uuid.uuid4().hex[:6]}@example.com", "password": "a-good-passphrase",
                                                        "full_name": "Student"}).status_code == 403
    assert _parent_signup(client, code).status_code == 201
    assert family_api.router is not None


# -------------------------------------------------------------
# Bulk import
# -------------------------------------------------------------
def _upload(client, headers, content: bytes, name="students.csv", dry_run=True, who="admin"):
    return client.post(f"{API}/admin/import/students", headers=headers[who],
                       files={"file": (name, content, "application/octet-stream")}, data={"dry_run": str(dry_run).lower()})


def _csv(*lines):
    return ("\n".join(lines) + "\n").encode("utf-8-sig")


def test_template_is_an_excel_file_with_the_headings(client):
    from openpyxl import load_workbook

    r = client.get(f"{API}/import/template")
    assert r.status_code == 200 and "spreadsheetml" in r.headers["content-type"]
    ws = load_workbook(io.BytesIO(r.content)).worksheets[0]
    assert [c.value for c in ws[1]][:2] == ["Student name", "Grade"]


def test_dry_run_checks_every_row_and_saves_nothing(client, headers):
    tag = uuid.uuid4().hex[:5]
    content = _csv(
        "Student Name,Class,Section,Class name,Student email,Parent name,Parent email,Parent phone",
        f"Anaya {tag},VI,a,6A Import {tag},,Sunita {tag},sunita.{tag}@example.com,98765 43210",
        f"Vivaan {tag},Class 7,B,,,,,",
        ",6,A,,,,,",
        f"Zoya {tag},13,A,,,,,",
        f"Ishaan {tag},6,A,,not-an-email,,,",
        f"Anaya {tag},6th,A,,,,,",
    )
    db = SessionLocal()
    before = db.query(UserDB).count()
    db.close()
    r = _upload(client, headers, content)
    assert r.status_code == 200, r.text
    body = r.json()
    rows = {x["row"]: x for x in body["rows"]}
    assert rows[2]["grade"] == 6 and rows[2]["section"] == "A" and not rows[2]["errors"]
    assert rows[3]["grade"] == 7 and not rows[3]["errors"]
    assert "Student name is missing" in rows[4]["errors"]
    assert any("1 to 12" in e for e in rows[5]["errors"])
    assert any("does not look right" in e for e in rows[6]["errors"])
    assert any("Same student as row 2" in e for e in rows[7]["errors"])
    s = body["summary"]
    assert (s["ready"], s["problems"], s["new_students"], s["new_parents"]) == (2, 4, 2, 1)
    assert s["new_classes"] == [f"6A Import {tag}"]
    db = SessionLocal()
    assert db.query(UserDB).count() == before
    assert db.query(ClassDB).filter_by(name=f"6A Import {tag}").first() is None
    db.close()


def test_import_creates_accounts_classes_and_links_and_a_second_upload_adds_nothing(client, headers):
    tag = uuid.uuid4().hex[:5]
    content = _csv(
        "Student name,Grade,Section,Class name,Student email,Parent name,Parent email,Parent phone",
        f"Advik {tag} Nair,6,A,6B Import {tag},,Lata {tag},lata.{tag}@example.com,9876543210",
        f"Saanvi {tag} Nair,6,A,6B Import {tag},,Lata {tag},lata.{tag}@example.com,",
        f"Reyansh {tag},6,A,,reyansh.{tag}@example.com,,,",
        f"अर्जुन {uuid.uuid4().int % 100000},6,A,,,,,",
    )
    r = _upload(client, headers, content, dry_run=False)
    assert r.status_code == 200, r.text
    rows = r.json()["rows"]
    assert all(not x["errors"] and x["student_status"] == "new" for x in rows)
    advik, saanvi, reyansh, arjun = rows
    assert "@" not in advik["login"] and advik["login"].startswith("advik.n")
    assert reyansh["login"] == f"reyansh.{tag}@example.com"
    assert arjun["login"].startswith("student")  # a name with no Latin letters still gets a usable login
    assert all(len(x["family_code"]) == 9 for x in rows)
    # Siblings share one new parent account; its password is shown once.
    assert advik["parent_password"] and not saanvi.get("parent_password")
    assert advik["parent_login"] == saanvi["parent_login"] == f"lata.{tag}@example.com"

    student = login(client, advik["login"], advik["password"])
    assert student["role"] == "STUDENT" and student["grade_level"] == 6
    parent = login(client, advik["parent_login"], advik["parent_password"])
    kids = {c["full_name"] for c in client.get(f"{API}/parent/children", headers=_h(parent["token"])).json()}
    assert kids == {f"Advik {tag} Nair", f"Saanvi {tag} Nair"}
    db = SessionLocal()
    klass = db.query(ClassDB).filter_by(name=f"6B Import {tag}").one()
    assert klass.school_id == "sch_demo_01" and db.query(ClassMemberDB).filter_by(class_id=klass.id).count() == 2
    assert db.query(ContactChannelDB).filter_by(user_id=parent["id"]).one().whatsapp_number == "919876543210"
    count = db.query(UserDB).count()
    db.close()

    again = _upload(client, headers, content, dry_run=False).json()
    assert all(x["student_status"] == "existing" and not x.get("password") for x in again["rows"])
    assert [x["family_code"] for x in again["rows"]] == [x["family_code"] for x in rows]
    db = SessionLocal()
    assert db.query(UserDB).count() == count
    assert db.query(ParentStudentLinkDB).filter_by(parent_id=parent["id"]).count() == 2
    db.close()


def test_import_reads_excel_files_and_refuses_bad_ones(client, headers):
    from openpyxl import Workbook

    tag = uuid.uuid4().hex[:5]
    wb = Workbook()
    ws = wb.active
    ws.append(["Our school list"])  # a title row above the headings is fine
    ws.append(["Name", "Std", "Sec"])
    ws.append([f"Excel {tag}", 6.0, "C"])
    buf = io.BytesIO()
    wb.save(buf)
    r = _upload(client, headers, buf.getvalue(), name="list.xlsx")
    assert r.status_code == 200, r.text
    assert r.json()["rows"][0]["grade"] == 6 and r.json()["rows"][0]["section"] == "C"

    assert _upload(client, headers, b"\xd0\xcf\x11\xe0junk", name="old.xls").status_code == 422
    assert _upload(client, headers, _csv("Pupil,Year", "A,6")).status_code == 422  # headings not found
    assert _upload(client, headers, _csv("Student name,Grade", "A,6"), who="teacher").status_code == 403
    assert _upload(client, headers, _csv("Student name,Grade", "A,6"), who="student").status_code == 403


def test_import_will_not_take_over_an_account_from_another_role(client, headers):
    content = _csv("Student name,Grade,Student email,Parent email", "Takeover,6,sarah.davis@predictara.edu,",
                   "Other,6,,admin@predictara.edu")
    rows = _upload(client, headers, content).json()["rows"]
    assert "belongs to another account" in rows[0]["errors"][0]
    assert "non-parent account" in rows[1]["errors"][0]


def test_import_refuses_an_email_used_for_a_student_in_one_row_and_a_parent_in_another(client, headers):
    tag = uuid.uuid4().hex[:5]
    content = _csv("Student name,Grade,Student email,Parent email",
                   f"First {tag},6,shared.{tag}@example.com,",
                   f"Second {tag},6,,shared.{tag}@example.com",
                   f"Third {tag},6,,third.{tag}@example.com",
                   f"Fourth {tag},6,third.{tag}@example.com,")
    r = _upload(client, headers, content, dry_run=False)
    assert r.status_code == 200, r.text  # this used to fail at the database with a duplicate email
    rows = r.json()["rows"]
    assert not rows[0]["errors"] and rows[1]["errors"] == ["Parent email is the student email in row 2"]
    assert not rows[2]["errors"] and rows[3]["errors"] == ["Student email is the parent email in row 4"]
    assert re.fullmatch(r"[a-z]+-[a-z]+-\d{4}", rows[0]["password"])  # two words and a number


def test_import_queries_do_not_grow_with_the_number_of_rows(client, headers):
    from sqlalchemy import event

    from app.core.database import engine

    statements = []

    def count(*_):
        statements.append(1)

    def run(n):
        name = "".join(random.choice(string.ascii_lowercase) for _ in range(10))  # a login ID no one has yet
        tag = uuid.uuid4().hex[:5]
        lines = ["Student name,Grade,Section,Class name,Parent email,Parent phone"]
        lines += [f"{name} Kid{i},6,A,6Q {tag},p{i}.{tag}@example.com,98765 4321{i % 10}" for i in range(n)]
        statements.clear()
        event.listen(engine, "before_cursor_execute", count)
        try:
            r = _upload(client, headers, _csv(*lines), dry_run=False)
        finally:
            event.remove(engine, "before_cursor_execute", count)
        assert r.status_code == 200 and r.json()["summary"]["new_students"] == n, r.text
        return len(statements)

    few, many = run(3), run(30)
    assert many <= few + 2, (few, many)


def test_import_refuses_an_excel_file_that_unpacks_to_too_much(client, headers):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/worksheets/sheet1.xml", b"<" * (26 * 1024 * 1024))
    assert len(buf.getvalue()) < 1024 * 1024  # small to upload, big once unpacked
    assert _upload(client, headers, buf.getvalue(), name="big.xlsx").status_code == 413


def test_import_turns_a_damaged_excel_file_away_politely(client, headers):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xl/workbook.xml", "<workbook/>")
    data = bytearray(buf.getvalue())
    at = data.find(b"PK\x01\x02")  # the zip's directory entry
    data[at + 6:at + 8] = (101).to_bytes(2, "little")  # says it needs zip version 10.1, which Python refuses
    assert _upload(client, headers, bytes(data), name="damaged.xlsx").status_code == 422


def test_import_reads_only_as_far_as_it_needs(client, headers, monkeypatch):
    from app.api import imports

    over = _upload(client, headers, _csv("Student name,Grade", *[f"Pupil {i},6" for i in range(imports.MAX_ROWS + 200)]))
    assert over.status_code == 422 and f"At most {imports.MAX_ROWS}" in over.text

    monkeypatch.setattr(imports, "BLANK_RUN_END", 5)
    monkeypatch.setattr(imports, "MAX_SCAN_ROWS", 40)
    tag = uuid.uuid4().hex[:5]
    # A long run of blank rows ends the list (like formatted, empty rows below it).
    content = _csv("Student name,Grade", f"Kept {tag},6", "", "", "", "", "", f"Ignored {tag},6")
    rows = _upload(client, headers, content).json()["rows"]
    assert [r["student_name"] for r in rows] == [f"Kept {tag}"]
    # Rows spread over more lines than are looked at are refused rather than half read.
    spread = ["Student name,Grade"] + [line for i in range(15) for line in (f"Spread{i} {tag},6", "", "")]
    r = _upload(client, headers, _csv(*spread))
    assert r.status_code == 422 and "too many rows" in r.text


# -------------------------------------------------------------
# Hindi
# -------------------------------------------------------------
def test_tutor_answers_in_hindi_when_the_app_is_in_hindi(client, headers, monkeypatch):
    from app.api import tutor as tutor_module

    prompts = []
    monkeypatch.setattr(tutor_module.gemini_service, "generate_text", lambda prompt, **kw: prompts.append((prompt, kw)) or "ठीक है")
    r = client.post(f"{API}/tutor/ask", headers={**headers["student"], "X-Language": "hi"}, json={"message": "What is a fraction?"})
    assert r.status_code == 200 and r.json()["reply"] == "ठीक है"
    assert "Devanagari" in prompts[-1][0] and prompts[-1][1]["cache_key_parts"]["lang"] == "hi"
    client.post(f"{API}/tutor/ask", headers={**headers["student"], "X-Language": "xx"}, json={"message": "What is a fraction?"})
    assert "Devanagari" not in prompts[-1][0] and prompts[-1][1]["cache_key_parts"]["lang"] == "en"


def test_new_questions_are_asked_for_in_hindi():
    from app.services.ai_content import build_test_prompt

    slot = (0, {"concept": {"id": "c1", "name": "Fractions"}, "category": "basic_understanding", "difficulty": "easy"})
    assert "Devanagari" in build_test_prompt([slot], 6, "Mathematics", [], language="hi")
    assert "Devanagari" not in build_test_prompt([slot], 6, "Mathematics", [])


# -------------------------------------------------------------
# Sign-in tabs
# -------------------------------------------------------------
def test_sign_in_tab_must_match_the_account(client):
    ok = client.post(f"{API}/auth/login", json={"email": "sarah.davis@predictara.edu", "password": DEMO_PASSWORD, "role": "Teacher"})
    assert ok.status_code == 200 and ok.json()["token"]
    wrong = client.post(f"{API}/auth/login", json={"email": "sarah.davis@predictara.edu", "password": DEMO_PASSWORD, "role": "STUDENT"})
    assert wrong.status_code == 403 and "teacher account" in wrong.json()["detail"] and "token" not in wrong.text
    # A wrong password still says only that the details are wrong, whichever tab was picked.
    bad = client.post(f"{API}/auth/login", json={"email": "sarah.davis@predictara.edu", "password": "nope-nope-1", "role": "STUDENT"})
    assert bad.status_code == 401
    assert client.post(f"{API}/auth/login", json={"email": "sarah.davis@predictara.edu", "password": DEMO_PASSWORD}).status_code == 200
