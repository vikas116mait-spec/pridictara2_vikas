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
import zipfile
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.config import settings
from app.core.database import chunked, get_db
from app.core.security import hash_password
from app.models.db_models import ClassDB, ClassMemberDB, ContactChannelDB, ParentStudentLinkDB, UserDB
from app.models.schemas import offered_classes_text
from app.services import family, notify

router = APIRouter(tags=["bulk import"])

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 1000
MAX_COLS = 40  # columns read from each row; the template has 8
MAX_UNZIPPED = 25 * 1024 * 1024  # an .xlsx is a zip file, and a small one can unpack to gigabytes
MAX_SCAN_ROWS = 20_000  # rows looked at, blank ones included
BLANK_RUN_END = 1000  # this many blank rows in a row are taken as the end of the sheet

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
          "melon", "koala", "robin", "amber", "coral", "lemon", "bison", "tulip", "cloud", "olive", "raven", "peach",
          "apple", "grape", "honey", "lilac", "daisy", "hippo", "camel", "whale", "ocean", "beach", "cocoa", "piano",
          "magic", "orbit", "pixel", "lunar", "solar", "stone", "flame", "frost", "banjo", "gecko", "llama", "moose",
          "lemur", "sloth", "crane", "heron", "finch", "swan", "wolf", "bear", "lion", "star", "moon", "leaf",
          "kite", "rocket", "planet", "bamboo"]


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
def _collect(rows: Iterable[Sequence]) -> List[List[str]]:
    """
    Cell text by row, with a blank row kept as [] so row numbers stay right. Reads only as far as it needs to, so
    a huge or mostly empty sheet costs little: it stops a few rows past MAX_ROWS students (enough for that check
    to fail) and at a long run of blank rows, such as the formatted but empty rows below a list.
    """
    out: List[List[str]] = []
    filled = blank_run = 0
    for row in rows:
        cells = [_cell(v) for v in row[:MAX_COLS]]
        if any(cells):
            out.append(cells)
            filled += 1
            blank_run = 0
            if filled > MAX_ROWS + 10:  # the headings are in the first 10 rows, so over MAX_ROWS students follow
                break
        else:
            out.append([])
            blank_run += 1
            if blank_run >= BLANK_RUN_END:
                break
        if len(out) >= MAX_SCAN_ROWS:
            raise HTTPException(status_code=422, detail="This sheet has too many rows. Copy just the students into a new sheet and upload that.")
    return out


def _read_xlsx(data: bytes) -> List[List[str]]:
    unreadable = "Could not open this Excel file. Save it again as .xlsx and try once more."
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            unzipped = sum(info.file_size for info in zf.infolist())
    except Exception as exc:  # a damaged zip raises more than BadZipFile, e.g. NotImplementedError or UnicodeDecodeError
        raise HTTPException(status_code=422, detail=unreadable) from exc
    if unzipped > MAX_UNZIPPED:
        raise HTTPException(status_code=413, detail="This Excel file holds too much. Copy just the students into a new workbook and upload that.")
    try:
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=unreadable) from exc
    try:
        return _collect(wb.worksheets[0].iter_rows(values_only=True, max_col=MAX_COLS))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=422, detail=unreadable) from exc
    finally:
        wb.close()


def _read_rows(filename: str, data: bytes) -> List[List[str]]:
    name = (filename or "").lower()
    if name.endswith(".xls") and not name.endswith(".xlsx"):
        raise HTTPException(status_code=422, detail="This is an old Excel file (.xls). In Excel, choose File > Save As > Excel Workbook (.xlsx) and upload that.")
    if name.endswith(".xlsx") or data[:2] == b"PK":
        return _read_xlsx(data)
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
    try:
        return _collect(csv.reader(io.StringIO(text), dialect))
    except csv.Error as exc:
        raise HTTPException(status_code=422, detail="Could not read this CSV file. Save it again from Excel, or upload the .xlsx file.") from exc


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
    elif out["grade"] not in settings.offered_classes:
        out["errors"].append(f"Grade {out['grade']} is not offered: choose {offered_classes_text()}")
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
def _login_base(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    parts = re.findall(r"[a-z]+", ascii_name)
    return (parts[0][:12] + ("." + parts[-1][0] if len(parts) > 1 else "")) if parts else "student"


def _login_ids(db: Session, names: List[str]) -> List[str]:
    """
    'Aarav Sharma' -> 'aarav.s4821': one unused login ID per name, checked a batch at a time rather than one query
    each. An ID never contains '@', so it can't clash with a real email address.
    """
    bases = [_login_base(n) for n in names]
    logins: List[str] = [""] * len(names)
    tried: Set[str] = set()
    todo = list(range(len(names)))
    while todo:
        picks: Dict[int, str] = {}
        for i in todo:
            login = f"{bases[i]}{secrets.randbelow(9000) + 1000}"
            while login in tried:
                login = f"{bases[i]}{secrets.randbelow(9000) + 1000}"
            tried.add(login)
            picks[i] = login
        used: Set[str] = set()
        for part in chunked(picks.values()):
            used.update(e for (e,) in db.query(UserDB.email).filter(UserDB.email.in_(part)))
        todo = [i for i, login in picks.items() if login in used]
        for i, login in picks.items():
            if login not in used:
                logins[i] = login
    return logins


def _password() -> str:
    """Two words and a number, such as 'mango-tiger-4821': easy for a child to type, one of about 37 million."""
    return f"{secrets.choice(_WORDS)}-{secrets.choice(_WORDS)}-{secrets.randbelow(9000) + 1000}"


def _students_by_name(db: Session, school_id: Optional[str], rows: List[dict]) -> Dict[Tuple[str, int], List[UserDB]]:
    """Students of the school with the name (any case) of one of these rows, by (name, grade), oldest first."""
    found: Dict[Tuple[str, int], List[UserDB]] = {}
    lowered = func.lower(UserDB.full_name)
    for part in chunked({r["student_name"].lower() for r in rows}):
        q = db.query(UserDB, lowered).filter(UserDB.role == "STUDENT", lowered.in_(part))
        q = q.filter(UserDB.school_id == school_id) if school_id else q.filter(UserDB.school_id.is_(None))
        for user, name in q.order_by(UserDB.created_at, UserDB.id):
            found.setdefault((name, user.grade_level), []).append(user)
    return found


def _same_student(found: Dict[Tuple[str, int], List[UserDB]], r: dict) -> Optional[UserDB]:
    """A student already in the school with this row's name and grade, and its section when the row gives one."""
    for user in found.get((r["student_name"].lower(), r["grade"]), []):
        if not r["section"] or user.section == r["section"]:
            return user
    return None


def _plan(db: Session, admin: UserDB, rows: List[dict]) -> None:
    """
    Works out, for each good row, which accounts exist and what will be made. Adds errors where it can't.
    Accounts are looked up for all rows together, so the number of queries does not grow with the sheet.
    """
    school_id = admin.school_id
    todo: List[dict] = []
    seen_students: Dict[str, int] = {}
    for r in rows:
        if r["errors"]:
            continue
        ident = r["student_email"] or f"{r['student_name'].lower()}|{r['grade']}|{r['section'] or ''}"
        if ident in seen_students:
            r["errors"].append(f"Same student as row {seen_students[ident]}")
            continue
        seen_students[ident] = r["row"]
        todo.append(r)

    by_email: Dict[str, UserDB] = {}
    for part in chunked({e for r in todo for e in (r["student_email"], r["parent_email"]) if e}):
        by_email.update((u.email, u) for u in db.query(UserDB).filter(UserDB.email.in_(part)))
    same_name = _students_by_name(db, school_id, [r for r in todo if not r["student_email"]])
    new_emails: Dict[str, Tuple[str, int]] = {}  # email of an account this sheet makes -> (role, row)

    for r in todo:
        if r["student_email"]:
            student = by_email.get(r["student_email"])
            if student and (student.role != "STUDENT" or student.school_id != school_id):
                r["errors"].append("That student email belongs to another account")
                continue
        else:
            student = _same_student(same_name, r)
        if student and student.grade_level != r["grade"]:
            r["errors"].append("The grade differs from the existing student account")
            continue
        r["student_id"] = student.id if student else None
        r["student_status"] = "existing" if student else "new"
        r["_student"] = student

        parent = None
        if r["parent_email"]:
            parent = by_email.get(r["parent_email"])
            if parent and (parent.role != "PARENT" or parent.school_id != school_id):
                r["errors"].append("That parent email belongs to a non-parent account" if parent.school_id == school_id else "Email unavailable")
                continue
            r["parent_id"] = parent.id if parent else None
            r["parent_status"] = "existing" if parent else "new"
            r["_parent"] = parent

        # One new account per email: a student email in one row can't be a parent email in another.
        if r["student_email"] and student is None and new_emails.get(r["student_email"], ("STUDENT",))[0] != "STUDENT":
            r["errors"].append(f"Student email is the parent email in row {new_emails[r['student_email']][1]}")
            continue
        if r["parent_email"] and parent is None and new_emails.get(r["parent_email"], ("PARENT",))[0] != "PARENT":
            r["errors"].append(f"Parent email is the student email in row {new_emails[r['parent_email']][1]}")
            continue
        if r["student_email"] and student is None:
            new_emails.setdefault(r["student_email"], ("STUDENT", r["row"]))
        if r["parent_email"] and parent is None:
            new_emails.setdefault(r["parent_email"], ("PARENT", r["row"]))


def _classes(db: Session, admin: UserDB, good: List[dict], create: bool) -> List[str]:
    """
    Sets each row's class_id. Classes are matched by name within the school, ignoring case; a missing one is made
    when `create`. Returns the names of the classes that are (or, in a check, would be) new.
    """
    wanted: Dict[str, Tuple[str, int]] = {}
    for r in good:
        if r["class_name"]:
            wanted.setdefault(r["class_name"].lower(), (r["class_name"], r["grade"]))
    if not wanted:
        return []
    found: Dict[str, ClassDB] = {}
    ambiguous = set()
    lowered = func.lower(ClassDB.name)
    for part in chunked(wanted):
        q = db.query(ClassDB, lowered).filter(lowered.in_(part))
        q = q.filter(ClassDB.school_id == admin.school_id) if admin.school_id else q.filter(ClassDB.school_id.is_(None))
        for klass, key in q.order_by(ClassDB.created_at, ClassDB.id):
            if key in found:
                ambiguous.add(key)
            found[key] = klass
    for row in good:
        if not row["class_name"]:
            continue
        key = row["class_name"].lower()
        if key in ambiguous:
            row["errors"].append("Several classes have this name. Give each subject class a unique name in Classes.")
        elif (found[key].grade_level if key in found else wanted[key][1]) != row["grade"]:
            row["errors"].append("Choose a class in the student's grade.")
    new_names = [name for key, (name, _) in wanted.items() if key not in found]
    if create:
        from app.api.classes import _new_code

        for key, (name, grade) in wanted.items():
            if key not in found:
                klass = ClassDB(school_id=admin.school_id, name=name, grade_level=grade, subject="Mathematics",
                                teacher_id=None, join_code=_new_code(db))
                db.add(klass)
                db.flush()  # gives the class its id, and the next new class's code check sees this code
                found[key] = klass
    for r in good:
        if r["class_name"]:
            klass = found.get(r["class_name"].lower())
            r["class_id"] = klass.id if klass else None
    return new_names


def _pairs(db: Session, left, right, left_ids: Set[str], right_ids: List[str]) -> Set[Tuple[str, str]]:
    """The (left, right) pairs already stored, for links such as class members, looked up in a few queries."""
    pairs: Set[Tuple[str, str]] = set()
    if left_ids and right_ids:
        for part in chunked(right_ids):
            pairs.update((a, b) for a, b in db.query(left, right).filter(left.in_(left_ids), right.in_(part)))
    return pairs


def _make_accounts(db: Session, admin: UserDB, good: List[dict]) -> None:
    """Makes the planned accounts, class places, parent links and family codes. Adds them; the caller commits."""
    new_students = [r for r in good if r["student_status"] == "new"]
    logins = iter(_login_ids(db, [r["student_name"] for r in new_students if not r["student_email"]]))
    for r in new_students:
        login = r["student_email"] or next(logins)
        password = _password()
        student = UserDB(id=f"usr_{uuid.uuid4().hex[:12]}", email=login, full_name=r["student_name"], role="STUDENT",
                         password_hash=hash_password(password), grade_level=r["grade"], section=r["section"] or "A",
                         school_id=admin.school_id)
        db.add(student)
        r.update(student_id=student.id, login=login, password=password, _student=student)
    new_parents: Dict[str, UserDB] = {}
    for r in good:
        if r["parent_email"] and r.get("parent_status") == "new" and r["parent_email"] not in new_parents:
            password = _password()  # siblings share a parent: one account, password shown once
            parent = UserDB(id=f"usr_{uuid.uuid4().hex[:12]}", email=r["parent_email"],
                            full_name=r["parent_name"] or f"Parent of {r['student_name']}", role="PARENT",
                            password_hash=hash_password(password), grade_level=r["grade"], section=None,
                            school_id=admin.school_id)
            db.add(parent)
            new_parents[r["parent_email"]] = parent
            r["parent_password"] = password
    db.flush()  # the accounts first: everything below refers to them

    codes = family.ensure_codes(db, [r["student_id"] for r in good])
    had_account = [r["student_id"] for r in good if r["student_status"] == "existing"]
    old_parents = {r["parent_id"] for r in good if r.get("parent_status") == "existing"}
    members = _pairs(db, ClassMemberDB.class_id, ClassMemberDB.student_id, {r["class_id"] for r in good if r.get("class_id")}, had_account)
    links = _pairs(db, ParentStudentLinkDB.student_id, ParentStudentLinkDB.parent_id, set(had_account), list(old_parents))
    contacts: Dict[str, ContactChannelDB] = {}
    for part in chunked(old_parents):
        contacts.update((c.user_id, c) for c in db.query(ContactChannelDB).filter(ContactChannelDB.user_id.in_(part)))

    for r in good:
        student = r["_student"]
        r["login"] = student.email
        r["family_code"] = family.pretty(codes[student.id])
        if r.get("class_id") and (r["class_id"], student.id) not in members:
            db.add(ClassMemberDB(class_id=r["class_id"], student_id=student.id))
            members.add((r["class_id"], student.id))
        if not r["parent_email"]:
            continue
        parent = new_parents.get(r["parent_email"]) or r["_parent"]
        if (student.id, parent.id) not in links:
            db.add(ParentStudentLinkDB(parent_id=parent.id, student_id=student.id))
            links.add((student.id, parent.id))
        r["parent_login"] = parent.email
        if r["parent_phone"]:
            contact = contacts.get(parent.id)
            if contact is None:
                contacts[parent.id] = ContactChannelDB(user_id=parent.id, whatsapp_number=r["parent_phone"], whatsapp_opt_in=False)
                db.add(contacts[parent.id])
            elif not contact.whatsapp_number:
                contact.whatsapp_number = r["parent_phone"]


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
        f"Required: Student name and Grade ({offered_classes_text()}; '6', 'Class 6' and 'VI' all work).",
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
def import_students(file: UploadFile = File(...), dry_run: bool = Form(True),
                    admin: UserDB = Depends(require_admin), db: Session = Depends(get_db)):
    # A plain def, so FastAPI runs it in a worker thread: reading the sheet and hashing passwords take a while,
    # and in an async route they would hold up every other request meanwhile.
    data = file.file.read(MAX_BYTES + 1)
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

    new_class_names = _classes(db, admin, good, create=not dry_run)
    good = [r for r in good if not r["errors"]]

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

    _make_accounts(db, admin, good)
    db.commit()
    return {"dry_run": False, "columns": columns, "summary": summary, "rows": [_public(r) for r in rows]}


def _public(r: dict) -> dict:
    keep = ("row", "student_name", "grade", "section", "class_name", "student_email", "parent_name", "parent_email",
            "errors", "notes", "student_status", "parent_status", "login", "password", "family_code", "parent_login",
            "parent_password")
    return {k: r.get(k) for k in keep}
