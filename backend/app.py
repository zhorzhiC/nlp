from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
import json
import threading
import time
import traceback
import uuid
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field
from typing import Literal
from .config import DATA, REPORTS, MODEL_NAME, BGE_PATH, LOCAL_MODEL_ID
from .corpus import load_corpus
from .generation import LocalGenerator
from .llm_models import cloud_generators, model_catalog, model_name
from .retrieval import SearchIndex
from .store import History

@asynccontextmanager
async def lifespan(app):
    yield
    index.close()

app = FastAPI(title="Научный RAG · Вариант 18", version="1.0.0", lifespan=lifespan)
index = SearchIndex()
generator = LocalGenerator()
history = History()
executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="coursework")
jobs, jobs_lock = {}, threading.Lock()

class SearchRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    method: Literal["bm25", "dense", "hybrid"] = "hybrid"
    chunk_size: Literal[256, 512, 1024] = 512
    top_k: int = Field(default=5, ge=1, le=10)
    paper_ids: list[str] = Field(default_factory=list, max_length=200)

class ChatRequest(SearchRequest):
    conversation_id: int | None = None
    model: str | None = Field(default=None, min_length=1, max_length=100)

class BuildRequest(BaseModel):
    chunk_size: Literal[256, 512, 1024] = 512

class CompareRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    chunk_size: Literal[256, 512, 1024] = 512
    top_k: Literal[3, 5, 10] = 5
    paper_ids: list[str] = Field(default_factory=list, max_length=200)
    model: str | None = Field(default=None, min_length=1, max_length=100)

def enqueue(function):
    with jobs_lock:
        if any(job["status"] in ("queued", "running") for job in jobs.values()):
            raise HTTPException(409, "Другая длительная задача уже выполняется")
        identifier = str(uuid.uuid4())
        jobs[identifier] = {"id": identifier, "status": "queued", "progress": {}}
    def update(value):
        with jobs_lock:
            jobs[identifier]["progress"] = value
    def run():
        jobs[identifier]["status"] = "running"
        try:
            value = function(update)
            jobs[identifier].update(status="completed", result=value)
        except Exception as error:
            traceback.print_exc()
            jobs[identifier].update(status="failed", error=str(error))
    executor.submit(run)
    return {"id": identifier, "status": "queued"}

@app.get("/health")
def health():
    return {"status": "ok", "papers": len(index.corpus["papers"]), "corpus_sha256": index.corpus["sha256"],
            "embedding_model": "BAAI/bge-m3", "embedding_path_exists": BGE_PATH.exists(), "llm": generator.status(),
            "indexes_loaded": list(index._banks)}

@app.get("/api/models")
def models():
    return model_catalog(generator)

@app.get("/api/papers")
def papers(q: str = "", limit: int = Query(1000, ge=1, le=1000)):
    values = [p for p in index.corpus["papers"] if q.casefold() in (p["title"] + " " + p["abstract"]).casefold()]
    return {"total": len(values), "papers": [{k: v for k, v in p.items() if k != "paragraphs"} for p in values[:limit]]}

@app.get("/api/papers/{identifier}")
def paper(identifier: str):
    value = next((p for p in index.corpus["papers"] if p["id"] == identifier), None)
    if value is None:
        raise HTTPException(404, "Статья не найдена")
    return value

def retrieve(body, *, fresh_query=False):
    known = {p["id"] for p in index.corpus["papers"]}
    if set(body.paper_ids) - known:
        raise HTTPException(404, "Неизвестная статья в фильтре")
    if not known:
        raise HTTPException(409, "Корпус пуст. Подготовьте QASPER на ПК.")
    try:
        args = (body.message, body.method, body.chunk_size, body.top_k, body.paper_ids)
        return index.search(*args, use_query_cache=False) if fresh_query else index.search(*args)
    except (ValueError, OSError) as error:
        raise HTTPException(409, str(error)) from error

@app.post("/api/search")
def search(body: SearchRequest):
    return retrieve(body)

def select_generator(identifier):
    if identifier == LOCAL_MODEL_ID:
        selected_generator = generator
    elif identifier in cloud_generators:
        selected_generator = cloud_generators[identifier]
        if not selected_generator.status()["available"]:
            raise HTTPException(503, "Подключение Yandex не настроено на компьютере.")
    else:
        raise HTTPException(422, "Неизвестная модель. Обновите список моделей в приложении.")
    return selected_generator

def answer_request(body, selected_generator, *, fresh_query=False):
    started = time.perf_counter()
    identifier = body.model or LOCAL_MODEL_ID
    result = retrieve(body, fresh_query=fresh_query)
    try:
        generated = selected_generator.answer(body.message, result["hits"])
    except RuntimeError as error:
        raise HTTPException(503, str(error)) from error
    if generated.get("generation_error"):
        raise HTTPException(502, "Модель вернула некорректные символы или JSON. Повторите запрос.")
    public = {k: v for k, v in generated.items() if k != "raw_generation"}
    public.update(method=body.method, chunk_size=body.chunk_size, top_k=body.top_k, index_version=result["index_version"],
                  retrieval_seconds=result["seconds"], total_seconds=time.perf_counter() - started,
                  generation_seconds=generated.get("seconds", 0), retrieved_fragments=[
                      {key: hit[key] for key in ("id", "paper_id", "title", "section", "paragraph_ids", "text", "score") if key in hit}
                      | {"used_in_context": hit["id"] in generated.get("context_ids", [])} for hit in result["hits"]],
                  model_id=identifier, model_name=model_name(identifier),
                  provider="ollama" if identifier == LOCAL_MODEL_ID else "yandex")
    return public

@app.post("/api/chat")
def chat(body: ChatRequest):
    public = answer_request(body, select_generator(body.model or LOCAL_MODEL_ID))
    try:
        public["conversation_id"] = history.save(body.message, public, body.conversation_id)
    except ValueError as error:
        raise HTTPException(404, str(error)) from error
    return public

@app.post("/api/compare")
def compare(body: CompareRequest):
    selected_generator = select_generator(body.model or LOCAL_MODEL_ID)
    replies = []
    for method in ("bm25", "dense", "hybrid"):
        request = ChatRequest(**body.model_dump(), method=method)
        try:
            replies.append({"method": method, "reply": answer_request(request, selected_generator, fresh_query=True)})
        except HTTPException as error:
            replies.append({"method": method, "error": error.detail, "status_code": error.status_code})
    return {"question": body.message, "chunk_size": body.chunk_size, "top_k": body.top_k,
            "model_name": model_name(body.model or LOCAL_MODEL_ID), "paper_ids": body.paper_ids,
            "results": replies}

@app.get("/api/conversations")
def conversations():
    return history.list()

@app.get("/api/conversations/{identifier}")
def messages(identifier: int):
    return history.messages(identifier)

@app.post("/api/index/build")
def build(body: BuildRequest):
    return enqueue(lambda progress: index.build(body.chunk_size, progress))

@app.get("/api/jobs/{identifier}")
def job(identifier: str):
    if identifier not in jobs:
        raise HTTPException(404, "Задача не найдена; сервер мог быть перезапущен")
    return jobs[identifier]

@app.post("/api/experiments/run")
def experiment_run():
    from .experiments import run_experiments
    return enqueue(lambda progress: run_experiments(index, generator, progress))

@app.get("/api/experiments")
def experiments():
    path = REPORTS / "results.json"
    result = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"status": "not_run", "retrieval": [], "generation": []}
    result["corpus_matches"] = result.get("corpus_sha256") == index.corpus["sha256"]
    result["corpus_note"] = "" if result["corpus_matches"] else "Результаты получены на прежнем корпусе; для расширенной библиотеки эксперименты нужно повторить."
    from .analytics import load_analytics
    result["analytics"] = load_analytics(result, REPORTS)
    return result
