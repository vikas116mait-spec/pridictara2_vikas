"""
Checks the curriculum files (app/data/curriculum/*.json) and sample questions (app/data/sample_questions/*.jsonl)
without a database. Run it after editing either:

    python -m scripts.check_curriculum              # every file
    python -m scripts.check_curriculum CH01_INT7    # only these chapters (ids or prefixes)

Exits 1 and lists the problems if anything is wrong.
"""

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from app.data.additional_chapters import ADDITIONAL_CHAPTERS
from scripts.load_sample_questions import DATA_DIR, parse_line

DATA = Path(__file__).resolve().parent.parent / "app" / "data"
RECORD_TYPES = {"concept", "edge", "misconception", "intervention", "mastery_rule"}
EDGE_RELATIONS = {"prerequisite_of", "supports", "requires", "related_to", "applied_in", "contrasted_with"}
MIN_CONCEPTS, MIN_QUESTIONS, MIN_TEST_PER_CONCEPT = 5, 18, 2


def concept_id_ok(cid: str) -> bool:
    return bool(re.fullmatch(r"[A-Z]+[0-9]*-\d{2}", cid))


def main(only: set) -> int:
    problems = []
    kg = json.loads((DATA / "class6_knowledge_graph.json").read_text(encoding="utf-8"))
    chapters = {**{c["prefix"]: {**c, "class_level": 6, "subject": "Mathematics"} for c in kg["chapters"]},
                **{c["prefix"]: c for c in ADDITIONAL_CHAPTERS}}
    known = {r["id"] for items in kg["records_by_type"].values() for r in items}
    concepts = {r["id"] for r in kg["records_by_type"]["concept"]} | {f"{c['prefix']}-01" for c in ADDITIONAL_CHAPTERS}
    file_concepts = defaultdict(list)
    records = []
    for path in sorted((DATA / "curriculum").glob("*.json")):
        try:
            book = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            problems.append(f"{path.name}: not valid JSON ({e})")
            continue
        for ch in book.get("chapters", []):
            missing = {"id", "number", "name", "prefix", "domain", "pages", "class_level", "subject"} - set(ch)
            if missing:
                problems.append(f"{path.name}: chapter {ch.get('id')} is missing {sorted(missing)}")
            if ch.get("prefix") in chapters and chapters[ch["prefix"]]["id"] != ch.get("id"):
                problems.append(f"{path.name}: prefix {ch['prefix']} is already used by {chapters[ch['prefix']]['id']}")
            chapters[ch.get("prefix")] = ch
        for r in book.get("records", []):
            records.append((path.name, r))
    ids = Counter(r.get("id") for _, r in records)
    for rid, n in ids.items():
        if n > 1:
            problems.append(f"record id {rid} is used {n} times")
    for _fname, r in records:
        if r.get("record_type") == "concept":
            concepts.add(r["id"])
            file_concepts[r["id"].split("-")[0]].append(r["id"])
    for fname, r in records:
        rid, rtype = r.get("id", "?"), r.get("record_type")
        where = f"{fname}: {rid}"
        if rtype not in RECORD_TYPES:
            problems.append(f"{where}: record_type {rtype!r} is not one of {sorted(RECORD_TYPES)}")
            continue
        if not str(r.get("name") or "").strip():
            problems.append(f"{where}: needs a name")
        if rtype == "concept":
            if not concept_id_ok(rid):
                problems.append(f"{where}: concept ids look like PREFIX-01")
            elif rid.split("-")[0] not in chapters:
                problems.append(f"{where}: no chapter has the prefix {rid.split('-')[0]}")
            if len(str(r.get("description") or "")) < 30:
                problems.append(f"{where}: description is too short")
            continue
        if rid in known:
            problems.append(f"{where}: id already used in the Class 6 Mathematics graph")
        st = str(r.get("source_or_target") or "")
        if rtype == "edge":
            parts = [p.strip() for p in st.split("->")]
            if len(parts) != 2:
                problems.append(f"{where}: source_or_target must be 'A -> B'")
                continue
            for p in parts:
                if p not in concepts:
                    problems.append(f"{where}: unknown concept {p}")
            if r.get("relation") not in EDGE_RELATIONS:
                problems.append(f"{where}: relation {r.get('relation')!r} is not one of {sorted(EDGE_RELATIONS)}")
        else:
            for p in (t.strip() for t in st.split("/")):
                if p not in concepts:
                    problems.append(f"{where}: unknown concept {p!r} in source_or_target")
            if rtype in ("misconception", "intervention") and not str(r.get("intervention_or_followup") or "").strip():
                problems.append(f"{where}: needs intervention_or_followup")

    wanted = [c for c in chapters.values()
              if not only or c["id"] in only or c["prefix"] in only]
    for ch in wanted:
        if not file_concepts.get(ch["prefix"]):
            continue  # chapters without a curriculum file are not checked
        n = len(file_concepts[ch["prefix"]])
        if n < MIN_CONCEPTS:
            problems.append(f"{ch['id']}: only {n} topics (need {MIN_CONCEPTS}+)")
        qfile = DATA_DIR / f"{ch['id']}.jsonl"
        if not qfile.exists():
            problems.append(f"{ch['id']}: no question file {qfile.name}")
            continue
        per_concept = Counter()
        total = 0
        seen = set()
        for n_line, line in enumerate(qfile.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                item = parse_line(json.loads(line))
            except (ValueError, TypeError, json.JSONDecodeError) as e:
                problems.append(f"{qfile.name}:{n_line}: {e}")
                continue
            total += 1
            if item["prompt"] in seen:
                problems.append(f"{qfile.name}:{n_line}: same question text twice")
            seen.add(item["prompt"])
            if item["concept"] not in concepts or not item["concept"].startswith(ch["prefix"] + "-"):
                problems.append(f"{qfile.name}:{n_line}: topic {item['concept']!r} is not a topic of this chapter")
            if not item["practice"]:
                per_concept[item["concept"]] += 1
            if len(item["steps"]) < 2:
                problems.append(f"{qfile.name}:{n_line}: needs at least 2 solution steps")
        if total < MIN_QUESTIONS:
            problems.append(f"{ch['id']}: only {total} questions (need {MIN_QUESTIONS}+)")
        for cid in file_concepts[ch["prefix"]]:
            if per_concept[cid] < MIN_TEST_PER_CONCEPT:
                problems.append(f"{ch['id']}: topic {cid} has {per_concept[cid]} test questions "
                                f"(need {MIN_TEST_PER_CONCEPT}+ with \"u\":\"t\")")

    # The loader matches questions by their text, so the same text in two files (or twice in one) is refused.
    texts = {}
    for qfile in sorted(DATA_DIR.glob("*.jsonl")):
        for n_line, line in enumerate(qfile.read_text(encoding="utf-8").splitlines(), start=1):
            try:
                text = str(json.loads(line).get("q") or "").strip() if line.strip() else ""
            except json.JSONDecodeError:
                continue
            if not text:
                continue
            if text in texts and texts[text][0] != qfile.name:
                problems.append(f"{qfile.name}:{n_line}: same question text as {texts[text][0]}:{texts[text][1]}")
            texts.setdefault(text, (qfile.name, n_line))

    checked = [c["id"] for c in wanted if file_concepts.get(c["prefix"])]
    print(f"Checked {len(checked)} chapter(s), {len(records)} curriculum record(s).")
    for p in problems:
        print("  !", p)
    print("OK" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(set(sys.argv[1:])))
