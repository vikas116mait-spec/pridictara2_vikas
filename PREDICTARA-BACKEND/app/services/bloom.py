"""Plan a mixed paper from approved questions. The written item has its own rubric."""
from collections import Counter
from secrets import SystemRandom

from fastapi import HTTPException

from app.core.config import settings

LEVELS = ("remember", "understand", "apply", "analyse", "evaluate")

TASKS = {
    "CH01_PAT": "Invent a number pattern with two alternating rules. Write six terms, describe both rules and show how you found the seventh term.",
    "CH02_LIN": "Design a street map with two parallel roads and one crossing road. Name the roads and describe how you would verify one pair of angles.",
    "CH03_NUM": "Invent a three-digit palindrome puzzle with a unique answer. Write the clues, solve it and explain why only one number works.",
    "CH04_DAT": "Invent data for four categories. Design a pictograph with a key, describe each row and explain one comparison supported by the data.",
    "CH05_PRM": "Create a real-life problem where two events repeat at different intervals. Find when they first coincide again and justify your solution.",
    "CH06_PER": "Design two rectangular gardens with equal area but different perimeters. Give dimensions, show both calculations and explain which uses less fencing.",
    "CH07_FRC": "Invent a sharing story using two fractions with different denominators. Write a question about the total, solve it and explain your method.",
    "CH08_CON": "Design a square frame of your own size. Describe how to construct it with geometric tools and give two checks for accuracy.",
    "CH09_SYM": "Design a tile pattern with exactly one line of symmetry. Describe the shapes, locate the line and explain why a second line would fail.",
    "CH10_INT": "Create a temperature story that crosses zero twice. Include three changes, show the calculations and explain the final temperature.",
}


REASONING = {
    "understand": ["Explain this idea in your own words."],
    "apply": ["Which rule or method did you choose?", "Show your working.", "How did you check your result?"],
    "analyse": ["Which parts or facts matter?", "Explain how they fit together."],
    "evaluate": ["What is your judgement?", "Give a reason or counterexample to support it."],
}


def reasoning_prompts(questions):
    tasks = {}
    for skill, prompts in REASONING.items():
        question = next((q for q in questions if q.bloom_level == skill), None)
        if question:
            tasks[question.id] = {"skill": skill, "prompts": prompts}
    return tasks


def reasoning_answers(session, submission):
    tasks = (session.state or {}).get("reasoning_tasks") or {}
    answers = {}
    for response in submission.reasoning:
        qid = response.question_id
        task = tasks.get(qid)
        if not task or qid in answers or len(response.steps) != len(task["prompts"]):
            raise HTTPException(422, "Use the written steps attached to this question exactly once.")
        answers[qid] = {**task, "steps": response.steps}
    return {"answers": answers} if answers else None


def distribution():
    return dict(zip(LEVELS, settings.BLOOM_DISTRIBUTION, strict=True))


def _assign(target, pool):
    counts = distribution()
    supply = Counter(q.bloom_level for q in pool)
    missing = {k: n - supply[k] for k, n in counts.items() if supply[k] < n}
    slots = list(Counter(counts).elements())
    chapters = target.get("chapter_ids") or [target["chapter_id"]]
    owners = {}
    available = {(q.chapter_id, q.bloom_level) for q in pool}

    # Reserve a distinct slot for every chapter, reassigning earlier choices as needed.
    def reserve(chapter, visited):
        for i, level in enumerate(slots):
            if i in visited or (chapter, level) not in available:
                continue
            visited.add(i)
            if i not in owners or reserve(owners[i], visited):
                owners[i] = chapter
                return True
        return False

    covered = target["mode"] != "concept" and all(reserve(c, set()) for c in chapters)
    return {"available": covered and not missing, "targets": {**counts, "create": 1},
            "shortage": missing, "covers_chapters": covered}, slots, owners


def coverage(target, pool):
    return _assign(target, pool)[0]


def comprehensive_test(target, pool, used, total_concepts):
    plan, slots, owners = _assign(target, pool)
    if not plan["available"]:
        raise HTTPException(409, "Insufficient approved questions for all skills and chapters. Choose a standard test.")
    random = SystemRandom()
    random.shuffle(pool)
    selected = []
    chapters, concepts, difficulty = Counter(), Counter(), Counter()
    # Fill all reservations first so a free choice cannot exhaust a reserved slot.
    for i in sorted(range(len(slots)), key=lambda j: j not in owners):
        candidates = (q for q in pool if q.bloom_level == slots[i] and
                      (i not in owners or owners[i] == q.chapter_id))
        q = min(candidates, key=lambda x: (
            chapters[x.chapter_id], x.bloom_source != "teacher", x.id in used,
            x.bloom_source != "gemini", concepts[x.concept_id] >= 2,
            concepts[x.concept_id] != 1, difficulty[x.difficulty],
        ))
        selected.append(q)
        pool.remove(q)
        chapters[q.chapter_id] += 1
        concepts[q.concept_id] += 1
        difficulty[q.difficulty] += 1
    random.shuffle(selected)
    anchor = min(selected, key=lambda q: chapters[q.chapter_id])
    task = {"chapter_id": anchor.chapter_id, "prompt": TASKS.get(
        anchor.chapter_id, f"Create an original problem about {anchor.concept_name}. "
        "Give enough information to solve it, show a solution and explain how you checked it.")}
    return {**target, "source": "question_bank", "difficulty": "mixed", "difficulty_counts": dict(difficulty),
            "total_questions": len(selected) + 1, "real_questions": len(selected), "new_questions": 0,
            "blueprint": dict(Counter(q.category for q in selected)), "resolved_concepts": list(concepts),
            "chapter_concept_count": total_concepts, "resolved_prerequisites": [], "questions": selected,
            "reasoning_tasks": reasoning_prompts(selected), "written_task": task, "bloom_targets": plan["targets"]}
