"""QASPER adapter: article text and evaluation annotations are separate artifacts."""
import hashlib
import json
from pathlib import Path
import random
import re
import tarfile
from .config import DATA

def normalized(text):
    return re.sub(r"\s+", " ", str(text)).strip()

def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

def read_archive(path):
    with tarfile.open(path, "r:gz") as archive:
        return {Path(member.name).name: json.load(archive.extractfile(member))
                for member in archive.getmembers() if member.isfile() and member.name.endswith(".json")}

def prepare(data=DATA, counts=(120, 40, 40), seed=42):
    raw = {}
    for archive in sorted((data / "raw").glob("qasper-*.tgz")):
        raw.update(read_archive(archive))
    papers, annotations, selected = [], {}, {}
    for split, count in zip(("train", "dev", "test"), counts):
        source = raw[f"qasper-{split}-v0.3.json"]
        ids = sorted(source)
        random.Random(seed).shuffle(ids)
        chosen = sorted(ids[:count])
        selected[split] = chosen
        annotations[split] = {key: source[key] for key in chosen}
        for key in chosen:
            original = source[key]
            sections = [{"name": "Abstract", "paragraphs": [original.get("abstract", "")]}] + original["full_text"]
            paragraphs = []
            for section_no, section in enumerate(sections):
                for paragraph_no, text in enumerate(section["paragraphs"]):
                    text = normalized(text)
                    if text:
                        paragraphs.append({"id": f"{key}:s{section_no}:p{paragraph_no}", "section": section["section_name"] if "section_name" in section else section.get("name", ""), "text": text})
            papers.append({"id": key, "title": original["title"], "abstract": normalized(original.get("abstract", "")),
                           "split": split, "url": f"https://arxiv.org/abs/{key}" if re.fullmatch(r"\d{4}\.\d{4,5}(v\d+)?", key) else "",
                           "paragraphs": paragraphs})
    supplements, supplement_versions = [], []
    for path in sorted((data / "supplements").glob("*.json")):
        supplement = json.loads(path.read_text(encoding="utf-8"))
        supplements.extend(supplement["papers"])
        supplement_versions.append(supplement["version"])
    # Show the additional Russian publications first in the mobile library.
    papers = supplements + papers
    ids = [p["id"] for p in papers]
    if len(ids) != len(set(ids)):
        raise ValueError("Paper overlap between dataset splits")
    version = "+".join(["qasper-0.3"] + supplement_versions)
    corpus = {"version": version, "seed": seed, "papers": papers}
    corpus["sha256"] = digest(corpus)
    data.mkdir(parents=True, exist_ok=True)
    (data / "corpus.json").write_text(json.dumps(corpus, ensure_ascii=False), encoding="utf-8")
    references = data / "references"
    references.mkdir(exist_ok=True)
    for split, value in annotations.items():
        (references / f"{split}.json").write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    stats = {"version": version, "seed": seed, "sha256": corpus["sha256"], "selected_papers": selected,
             "supplement_papers": len(supplements),
             "languages": {"ru": sum(p.get("language") == "ru" for p in papers), "en": sum(p.get("language", "en") == "en" for p in papers)},
             "papers": len(papers), "paragraphs": sum(len(p["paragraphs"]) for p in papers),
             "words": sum(len(p["text"].split()) for paper in papers for p in paper["paragraphs"]),
             "questions": {split: sum(len(p["qas"]) for p in values.values()) for split, values in annotations.items()}}
    (data / "corpus_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    return stats

def load_corpus(data=DATA):
    path = data / "corpus.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"papers": [], "sha256": "empty"}

def answer_kind(answer):
    if answer.get("unanswerable"):
        return "unanswerable"
    if answer.get("yes_no") is not None:
        return "yes_no"
    return "extractive" if answer.get("extractive_spans") else "free_form"

def cases_for_split(split, corpus, data=DATA):
    references = json.loads((data / "references" / f"{split}.json").read_text(encoding="utf-8"))
    lookup = {p["id"]: p for p in corpus["papers"]}
    cases = []
    for paper_id, paper in references.items():
        paragraphs = {normalized(p["text"]): p["id"] for p in lookup[paper_id]["paragraphs"]}
        for qa in paper["qas"]:
            answers = [a["answer"] for a in qa["answers"]]
            if not answers:
                continue
            evidence_sets = [[paragraphs[normalized(e)] for e in a.get("evidence", []) if normalized(e) in paragraphs] for a in answers]
            non_text = any(str(e).startswith("FLOAT SELECTED:") for a in answers for e in a.get("evidence", []))
            answerable = any(not a.get("unanswerable") for a in answers)
            cases.append({"id": qa["question_id"], "paper_id": paper_id, "question": qa["question"],
                          "query": f'In the paper "{paper["title"]}": {qa["question"]}',
                          "kind": answer_kind(next((a for a in answers if not a.get("unanswerable")), answers[0])),
                          "answerable": answerable, "ambiguous_answerability": len({a.get("unanswerable", False) for a in answers}) > 1,
                          "non_text_evidence": non_text, "evidence_sets": evidence_sets, "answers": answers})
    return sorted(cases, key=lambda c: c["id"])

def balanced_sample(cases, count=60, seed=42):
    groups = {}
    for case in cases:
        if case["non_text_evidence"] or (case["answerable"] and not any(case["evidence_sets"])):
            continue
        groups.setdefault(case["kind"], []).append(case)
    rng = random.Random(seed)
    for group in groups.values():
        rng.shuffle(group)
    output = []
    while len(output) < count and any(groups.values()):
        for kind in sorted(groups):
            if groups[kind] and len(output) < count:
                output.append(groups[kind].pop())
    return output
