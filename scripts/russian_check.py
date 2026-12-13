import json
from pathlib import Path
import re
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import httpx
from backend.config import REPORTS
from backend.corpus import normalized

reference = json.loads((REPORTS / "e2e.json").read_text(encoding="utf-8"))
questions = [
    "Какая базовая архитектура предложена в этой статье?",
    "В статье RUN используется архитектура encoder-decoder? Ответь кратко по-русски. Для источника скопируй короткую английскую фразу, не длиннее 60 символов.",
    "Какая базовая модель предложена? Дай ответ по-русски и приведи дословную короткую цитату на английском, до 60 символов.",
    "Что делает предложенная в статье базовая модель? Напиши целое предложение по-русски и короткую дословную цитату на английском.",
]
attempts = []
with httpx.Client(base_url="http://127.0.0.1:38018", timeout=600, trust_env=False) as client:
    for question in questions:
        response = client.post("/api/chat", json={"message": question, "paper_ids": [reference["paper"]], "method": "hybrid", "chunk_size": 256})
        response.raise_for_status()
        value = response.json()
        attempts.append({"question": question, "response": value})
        (REPORTS / "russian-smoke-attempts.json").write_text(json.dumps(attempts, ensure_ascii=True, indent=2), encoding="utf-8")
        if value["unanswerable"] or not value["sources"] or not re.search(r"[А-Яа-яЁё]", value["answer"]):
            continue
        for source in value["sources"]:
            paper = client.get("/api/papers/" + source["paper_id"]).json()
            selected = " ".join(p["text"] for p in paper["paragraphs"] if p["id"] in source["paragraph_ids"])
            assert normalized(source["quote"]) in normalized(selected)
        (REPORTS / "russian-smoke.json").write_text(json.dumps(value, ensure_ascii=True, indent=2), encoding="utf-8")
        print("Russian answer with verified source:", value["answer"], flush=True)
        break
    else:
        raise AssertionError("No grounded Russian-language answer; all attempts retained")
