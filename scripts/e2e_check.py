"""Real local-model smoke check using dev questions, never held-out test answers."""
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import httpx
from backend.config import REPORTS
from backend.corpus import load_corpus, cases_for_split, normalized

corpus = load_corpus()
cases = [c for c in cases_for_split("dev", corpus) if c["answerable"] and any(c["evidence_sets"]) and not c["non_text_evidence"]]
with httpx.Client(base_url="http://127.0.0.1:38018", timeout=600, trust_env=False) as client:
    selected = None
    attempts = []
    for case in cases[:5]:
        response = client.post("/api/chat", json={"message": case["query"], "method": "hybrid", "paper_ids": [case["paper_id"]]})
        response.raise_for_status()
        answer = response.json()
        attempts.append({"case_id": case["id"], "question": case["query"], "response": answer})
        if answer["sources"]:
            source = answer["sources"][0]
            paper = client.get("/api/papers/" + source["paper_id"]).json()
            originals = {p["id"]: p["text"] for p in paper["paragraphs"]}
            selected = {"question": case["query"], "response": answer, "paper": paper["id"], "verified_source":
                        normalized(source["quote"]) in normalized(" ".join(originals[pid] for pid in source["paragraph_ids"]))}
            assert selected["verified_source"]
            break
    if selected is None:
        (REPORTS / "e2e_attempts.json").write_text(json.dumps(attempts, ensure_ascii=False, indent=2), encoding="utf-8")
        raise AssertionError("No supported answer among dev smoke questions")
    refusal = client.post("/api/chat", json={"message": "What is the exact private password of the author's personal email account?", "paper_ids": [cases[0]["paper_id"]]})
    refusal.raise_for_status()
    assert refusal.json()["unanswerable"]
    messages = client.get(f'/api/conversations/{selected["response"]["conversation_id"]}').json()
    assert len(messages) == 2 and messages[1]["payload"]["sources"]
    selected.update(refusal=refusal.json(), history_persisted=True, attempts=attempts)
    (REPORTS / "e2e.json").write_text(json.dumps(selected, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"verified_source": selected["verified_source"], "question": selected["question"], "answer": selected["response"]["answer"],
                      "sources": len(selected["response"]["sources"]), "seconds": selected["response"]["total_seconds"], "refusal_verified": True}, ensure_ascii=False, indent=2))
