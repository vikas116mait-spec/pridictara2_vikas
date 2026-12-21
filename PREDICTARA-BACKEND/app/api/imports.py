"""
Bulk add students (and optionally their parents and classes) from an Excel or CSV sheet.

Two steps with the same file: first with dry_run=true, which checks every row and says what would happen, then
with dry_run=false, which does it. Nothing is half-done: rows with a problem are skipped, the rest are saved
together. A student already in the school (same email, or same name + grade + section) is reused, so uploading
the same sheet twice does not make duplicates.
"""
import csv
import io
import re
import secrets
import unicodedata
import uuid
from typing import Dict, List, Optional, Tuple

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.database import get_db
from app.core.security import hash_password
from app.models.db_models import ClassDB, ClassMemberDB, ContactChannelDB, ParentStudentLinkDB, UserDB
from app.services import family, notify

router = APIRouter(tags=["bulk import"])

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 1000

# Column -> header spellings accepted (compared in lower case, punctuation ignored). In India "class" usually
# means the grade, so a teaching group goes in "Class name".
HEADERS: Dict[str, List[str]] = {
    "student_name": ["student name", "student", "name", "full name", "student full name", "name of student"],
    "grade": ["grade", "class", "standard", "std", "grade level"],
    "section": ["section", "sec", "division", "div"],
    "class_name": ["class name", "class group", "group", "teaching group", "predictara class"],
    "student_email": ["student email", "email", "student login", "student email id", "email id"],
    "parent_name": ["parent name", "parent", "guardian name", "guardian", "father name", "mother name", "parent guardian name"],
    "parent_email": ["parent email", "guardian email", "parent email id"],
    "parent_phone": ["parent phone", "parent mobile", "phone", "mobile", "whatsapp", "parent whatsapp", "mobile number", "phone number", "parent mobile number"],
}
TEMPLATE_HEADERS = ["Student name", "Grade", "Section", "Class name", "Student email", "Parent name", "Parent email", "Parent phone"]
_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10, "xi": 11, "xii": 12}
_WORDS = ["mango", "tiger", "river", "lotus", "eagle", "panda", "maple", "comet", "pearl", "otter", "cedar", "zebra",
          "melon", "koala", "robin", "amber", "coral", "lemon", "bison", "tulip", "cloud", "olive", "raven", "peach"]


def _key(text) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)  # Excel stores 6 as 6.0 and phone numbers as large floats
    return " ".join(str(v).split())


# -------------------------------------------------------------
# Reading the file
# -------------------------------------------------------------
def _read_rows(filename: str, data: bytes) -> List[List[str]]:
    name = (filename or "").lower()
    if name.endswith(".xls") and not name.endswith(".xlsx"):
        raise HTTPException(status_code=422, detail="This is an old Excel file (.xls). In Excel, choose File > Save As > Excel Workbook (.xlsx) and upload that.")
    if name.endswith(".xlsx") or data[:2] == b"PK":
        try:
            from openpyxl import load_workbook

            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            ws = wb.worksheets[0]
            rows = [[_cell(v) for v in row] for row in ws.iter_rows(values_only=True)]
            wb.close()
            return rows
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=422, detail="Could not open this Excel file. Save it again as .xlsx and try once more.") from exc
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise HTTPException(status_code=422, detail="Could not read this file. Upload an Excel (.xlsx) or CSV file.")
    try:
        dialect = csv.Sniffer().sniff(text[:2000], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return [[_cell(v) for v in row] for row in csv.reader(io.StringIO(text), dialect)]


def _find_columns(rows: List[List[str]]) -> Tuple[int, Dict[str, int]]:
    """The header row (one of the first 10) and which column holds what."""
    for idx, row in enumerate(rows[:10]):
        keys = [_key(c) for c in row]
        cols: Dict[str, int] = {}
        for field, names in HEADERS.items():
            for i, k in enumerate(keys):
                if k in names and i not in cols.values():
                    cols[field] = i
                    break
        if "student_name" in cols and "grade" in cols:
            return idx, cols
    raise HTTPException(status_code=422, detail="Could not find the column headings. The first row needs at least 'Student name' and 'Grade'. Download the template to see the layout.")


# -------------------------------------------------------------
# Checking one row
# -------------------------------------------------------------
def _grade(text: str) -> Optional[int]:
    t = _key(text).replace("grade", "").replace("class", "").replace("std", "").strip()
    t = re.sub(r"(st|nd|rd|th)$", "", t).strip()
    if t in _ROMAN:
        return _ROMAN[t]
    return int(t) if t.isdigit() and 1 <= int(t) <= 12 else None


def _email(text: str) -> Tuple[Optional[str], bool]:
    """(normalised email or None, ok)."""
    if not text:
        return None, True
    try:
        return validate_email(text, check_deliverability=False).normalized.lower(), True
    except EmailNotValidError:
        return None, False


def _check_row(n: int, row: List[str], cols: Dict[str, int]) -> dict:
    get = lambda f: row[cols[f]].strip() if f in cols and cols[f] < len(row) else ""  # noqa: E731
    out = {"row": n, "errors": [], "notes": []}
    name = get("student_name")
    out["student_name"] = name[:100]
    if not name:
        out["errors"].append("Student name is missing")
    grade_text = get("grade")
    out["grade"] = _grade(grade_text)
    if out["grade"] is None:
        out["errors"].append(f"Grade '{grade_text}' is not a number from 1 to 12" if grade_text else "Grade is missing")
    out["section"] = get("section").upper()[:10] or None
    out["class_name"] = get("class_name")[:100] or None
    out["student_email"], ok = _email(get("student_email"))
    if not ok:
        out["errors"].append(f"Student email '{get('student_email')}' does not look right")
    out["parent_email"], ok = _email(get("parent_email"))
    if not ok:
        out["errors"].append(f"Parent email '{get('parent_email')}' does not look right")
    out["parent_name"] = get("parent_name")[:100] or None
    phone = get("parent_phone")
    out["parent_phone"] = notify.normalise_phone(phone) if phone else None
    if phone and not out["parent_phone"]:
        out["notes"].append(f"Phone '{phone}' skipped: not a mobile number")
    elif out["parent_phone"] and not out["parent_email"]:
        out["notes"].append("Phone kept only with a parent email; the parent can add it after signing up")
        out["parent_phone"] = None
    if out["parent_email"] and out["parent_email"] == out["student_email"]:
        out["errors"].append("Parent and student have the same email")
    return out


# -------------------------------------------------------------
# Accounts
# -------------------------------------------------------------
def _login_id(db: Session, name: str, taken: set) -> str:
    """'Aarav Sharma' -> 'aarav.s4821'. Never contains '@', so it can't clash with a real email address."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    parts = re.findall(r"[a-z]+", ascii_name)
    base = (parts[0][:12] + ("." + parts[-1][0] if len(parts) > 1 else "")) if parts else "student"
    while True:
        login = f"{base}{secrets.randbelow(9000) + 1000}"
        if login not in taken and not db.query(UserDB.id).filter_by(email=login).first():
            taken.add(login)
            return login


def _password() -> str:
    return f"{secrets.choice(_WORDS)}-{secrets.randbelow(9000) + 1000}"


def _same_student(db: Session, school_id: Optional[str], r: dict) -> Optional[UserDB]:
    q = db.query(UserDB).filter(UserDB.role == "STUDENT", func.lower(UserDB.full_name) == r["student_name"].lower(),
                                UserDB.grade_level == r["grade"])
    q = q.filter(UserDB.school_id == school_id) if school_id else q.filter(UserDB.school_id.is_(None))
    q = q.filter(UserDB.section == r["section"]) if r["section"] else q
    return q.first()


def _plan(db: Session, admin: UserDB, rows: List[dict]) -> None:
    """Works out, for each good row, which accounts exist and what will be made. Adds errors where it can't."""
    school_id = admin.school_id
    seen_students: Dict[str, int] = {}
    for r in rows:
        if r["errors"]:
            continue
        ident = r["student_email"] or f"{r['student_name'].lower()}|{r['grade']}|{r['section'] or ''}"
        if ident in seen_students:
            r["errors"].append(f"Same student as row {seen_students[ident]}")
            continue
        seen_students[ident] = r["row"]

        student = None
        if r["student_email"]:
            student = db.query(UserDB).filter_by(email=r["student_email"]).first()
            if student and (student.role != "STUDENT" or student.school_id != school_id):
                r["errors"].append("That student email belongs to another account")
                continue
        else:
            student = _same_student(db, school_id, r)
        r["student_id"] = student.id if student else None
        r["student_status"] = "existing" if student else "new"

        if r["parent_email"]:
            parent = db.query(UserDB).filter_by(email=r["parent_email"]).first()
            if parent and parent.role != "PARENT":
                r["errors"].append("That parent email belongs to a non-parent account")
                continue
            r["parent_id"] = parent.id if parent else None
            r["parent_status"] = "existing" if parent else "new"


def _class_for(db: Session, admin: UserDB, name: str, grade: int, made: Dict[str, ClassDB], create: bool) -> Tuple[Optional[ClassDB], bool]:
    """(class, is_new). Classes are matched by name within the school, ignoring case."""
    key = name.lower()
    if key in made:
        return made[key], False
    q = db.query(ClassDB).filter(func.lower(ClassDB.name) == key)
    q = q.filter(ClassDB.school_id == admin.school_id) if admin.school_id else q.filter(ClassDB.school_id.is_(None))
    klass = q.first()
    if klass:
        made[key] = klass
        return klass, False
    if not create:
        made[key] = None  # type: ignore[assignment]
        return None, True
    from app.api.classes import _new_code

    klass = ClassDB(school_id=admin.school_id, name=name, grade_level=grade, subject="Mathematics",
                    teacher_id=None, join_code=_new_code(db))
    db.add(klass)
    db.flush()
    made[key] = klass
    return klass, True


@router.get("/import/template")
def import_template():
    """An Excel file with the right column headings, two example rows and instructions. No sign-in needed."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "Students"
    ws.append(TEMPLATE_HEADERS)
    ws.append(["Aarav Sharma", 6, "A", "6A Maths", "", "Neha Sharma", "neha.sharma@example.com", "98765 43210"])
    ws.append(["Diya Patel", 6, "A", "6A Maths", "", "", "", ""])
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="2563EB")
    for col, width in zip("ABCDEFGH", (24, 8, 9, 16, 28, 22, 30, 16), strict=True):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A2"
    help_ws = wb.create_sheet("How to fill")
    for line in [
        "One row per student. Delete the two example rows before uploading.",
        "Required: Student name and Grade (1 to 12; '6', 'Class 6' and 'VI' all work).",
        "Section: optional, for example A.",
        "Class name: optional. Students with the same class name go into one class; a class that doesn't exist yet is made.",
        "Student email: optional. Without one, the student gets a login ID such as aarav.s4821.",
        "Parent name, Parent email: optional. With a parent email, a parent account is made (or found) and linked.",
        "Parent phone: optional, kept for WhatsApp updates later. Needs a parent email.",
        "Without a parent email, give the parent the student's family code from the results: they sign up with it.",
        "Uploading the same sheet again does not make duplicates: a student with the same email, or the same name, grade and section, is reused.",
    ]:
        help_ws.append([line])
    help_ws.column_dimensions["A"].width = 120
    buf = io.BytesIO()
    wb.save(buf)
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="predictara-students-template.xlsx"'})


@router.post("/admin/import/students")
async def import_students(file: UploadFile = File(...), dry_run: bool = Form(True),
                          admin: UserDB = Depends(require_admin), db: Session = Depends(get_db)):
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="The file is too big (over 2 MB). Split it into smaller sheets.")
    if not data:
        raise HTTPException(status_code=422, detail="The file is empty")
    raw = _read_rows(file.filename or "", data)
    header_idx, cols = _find_columns(raw)
    body = [(header_idx + 2 + i, row) for i, row in enumerate(raw[header_idx + 1:]) if any(c.strip() for c in row)]
    if not body:
        raise HTTPException(status_code=422, detail="There are no students under the headings")
    if len(body) > MAX_ROWS:
        raise HTTPException(status_code=422, detail=f"At most {MAX_ROWS} students per file. Split the sheet and upload each part.")

    rows = [_check_row(n, row, cols) for n, row in body]
    _plan(db, admin, rows)
    good = [r for r in rows if not r["errors"]]
    columns = sorted(cols, key=cols.get)

    made_classes: Dict[str, ClassDB] = {}
    new_class_names: List[str] = []
    for r in good:
        if r["class_name"]:
            klass, is_new = _class_for(db, admin, r["class_name"], r["grade"], made_classes, create=not dry_run)
            if is_new and r["class_name"] not in new_class_names:
                new_class_names.append(r["class_name"])
            r["class_id"] = klass.id if klass else None

    summary = {
        "rows": len(rows), "ready": len(good), "problems": len(rows) - len(good),
        "new_students": sum(1 for r in good if r["student_status"] == "new"),
        "existing_students": sum(1 for r in good if r["student_status"] == "existing"),
        "new_parents": len({r["parent_email"] for r in good if r.get("parent_status") == "new"}),
        "new_classes": new_class_names,
    }
    if dry_run:
        db.rollback()
        return {"dry_run": True, "columns": columns, "summary": summary, "rows": [_public(r) for r in rows]}

    taken: set = set()
    parents_made: Dict[str, Tuple[UserDB, str]] = {}
    for r in good:
        if r["student_status"] == "new":
            login = r["student_email"] or _login_id(db, r["student_name"], taken)
            password = _password()
            student = UserDB(id=f"usr_{uuid.uuid4().hex[:12]}", email=login, full_name=r["student_name"], role="STUDENT",
                             password_hash=hash_password(password), grade_level=r["grade"], section=r["section"] or "A",
                             school_id=admin.school_id)
            db.add(student)
            db.flush()
            r.update(student_id=student.id, login=login, password=password)
        else:
            student = db.get(UserDB, r["student_id"])
            r["login"] = student.email
        r["family_code"] = family.pretty(family.ensure_code(db, student.id))

        if r.get("class_id") and not db.query(ClassMemberDB).filter_by(class_id=r["class_id"], student_id=student.id).first():
            db.add(ClassMemberDB(class_id=r["class_id"], student_id=student.id))
            db.flush()

        if r["parent_email"]:
            if r["parent_email"] in parents_made:
                parent, _ = parents_made[r["parent_email"]]  # siblings share a parent: one account, password shown once
            elif r.get("parent_status") == "new":
                password = _password()
                parent = UserDB(id=f"usr_{uuid.uuid4().hex[:12]}", email=r["parent_email"],
                                full_name=r["parent_name"] or f"Parent of {r['student_name']}", role="PARENT",
                                password_hash=hash_password(password), grade_level=r["grade"], section=None,
                                school_id=admin.school_id)
                db.add(parent)
                db.flush()
                parents_made[r["parent_email"]] = (parent, password)
                r["parent_password"] = password
            else:
                parent = db.get(UserDB, r["parent_id"])
                parents_made[r["parent_email"]] = (parent, "")
            if not db.query(ParentStudentLinkDB).filter_by(parent_id=parent.id, student_id=student.id).first():
                db.add(ParentStudentLinkDB(parent_id=parent.id, student_id=student.id))
                db.flush()
            r["parent_login"] = parent.email
            if r["parent_phone"]:
                contact = db.get(ContactChannelDB, parent.id)
                if contact is None:
                    db.add(ContactChannelDB(user_id=parent.id, whatsapp_number=r["parent_phone"], whatsapp_opt_in=False))
                    db.flush()
                elif not contact.whatsapp_number:
                    contact.whatsapp_number = r["parent_phone"]
    db.commit()
    return {"dry_run": False, "columns": columns, "summary": summary, "rows": [_public(r) for r in rows]}


def _public(r: dict) -> dict:
    keep = ("row", "student_name", "grade", "section", "class_name", "student_email", "parent_name", "parent_email",
            "errors", "notes", "student_status", "parent_status", "login", "password", "family_code", "parent_login",
            "parent_password")
    return {k: r.get(k) for k in keep}
