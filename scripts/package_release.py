"""Verify measured results and package source, selected data and final artifacts."""
import hashlib
import json
from pathlib import Path
import sys
import zipfile
import xml.etree.ElementTree as ET
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.config import ROOT, DATA, REPORTS
from backend.corpus import load_corpus, normalized, digest
from backend.experiments import code_hash

report = json.loads((REPORTS / "results.json").read_text(encoding="utf-8"))
assert report["status"] == "completed"
current_corpus = load_corpus()
historical = report["corpus_sha256"] != current_corpus["sha256"]
if historical:
    baseline = json.loads((DATA / "evaluation_baseline/corpus.json").read_text(encoding="utf-8"))
    baseline_source = json.loads((DATA / "evaluation_baseline/backend_source.json").read_text(encoding="utf-8"))
    assert digest(baseline_source) == report["source_sha256"]
    assert baseline["sha256"] == report["corpus_sha256"]
    assert digest({k: v for k, v in baseline.items() if k != "sha256"}) == baseline["sha256"]
    current_papers = {p["id"]: p for p in current_corpus["papers"]}
    assert all(current_papers[p["id"]] == p for p in baseline["papers"])
else:
    assert report["source_sha256"] == code_hash(), "Results refer to different backend source"
assert report["test_count"] == 60
records_path = REPORTS / "runs" / report["fingerprint"][:20] / "test_predictions.json"
records = json.loads(records_path.read_text(encoding="utf-8"))
assert len(records) == 180
methods = {record["method"] for record in records}
assert methods == {"bm25", "dense", "hybrid"}
sets = [{record["id"] for record in records if record["method"] == method} for method in sorted(methods)]
assert all(len(s) == 60 and s == sets[0] for s in sets)
if report.get("postprocessing_replay"):
    replay = report["postprocessing_replay"]
    originals = json.loads((ROOT / replay["input_records"]).read_text(encoding="utf-8"))
    assert digest(originals) == replay["input_records_sha256"]
    original_by_key = {(r["method"], r["id"]): r for r in originals}
    for record in records:
        original = original_by_key[record["method"], record["id"]]
        assert record["retrieval"] == original["retrieval"]
        for key in ("raw_generation", "context_ids", "usage", "model"):
            assert record["generation"][key] == original["generation"][key]
for record in records:
    hits = {h["id"]: h for h in record["retrieval"]["hits"]}
    assert set(record["generation"]["context_ids"]) <= hits.keys()
    for source in record["generation"]["sources"]:
        hit = hits[source["chunk_id"]]
        assert normalized(source["quote"]) in normalized(hit["text"])
        assert set(source["paragraph_ids"]) <= set(hit["paragraph_ids"])

apk = ROOT / "artifacts/NLP-debug.apk"
assert apk.stat().st_size > 1_000_000
assert (REPORTS / "e2e.json").exists()
e2e = json.loads((REPORTS / "e2e.json").read_text(encoding="utf-8"))
assert e2e["verified_source"] is True
assert (REPORTS / "screenshots/05-results.png").exists()
assert (REPORTS / "screenshots/09-live-chat.png").exists()
assert (REPORTS / "screenshots/10-live-source.png").exists()
backend_tests = ET.parse(REPORTS / "backend-tests.xml").getroot()
android_tests = ET.parse(REPORTS / "android-tests.xml").getroot()
for root in (backend_tests, android_tests):
    assert not root.findall(".//failure") and not root.findall(".//error")
verification = {"status": "passed", "backend_source_sha256": code_hash(), "corpus_sha256": report["corpus_sha256"],
                "current_corpus_sha256": current_corpus["sha256"], "evaluation_is_historical": historical,
                "evaluation_scope": "Original 200 QASPER papers" if historical else "Current corpus",
                "test_answers": len(records), "identical_test_questions_across_methods": True, "citation_provenance": "passed",
                "raw_inference_replay_verified": bool(report.get("postprocessing_replay")),
                "live_android_chat_submission": "passed",
                "backend_unit_tests": len(backend_tests.findall(".//testcase")), "android_unit_tests": len(android_tests.findall(".//testcase")), "emulator_smoke": "passed", "real_model_e2e": "passed",
                "apk_sha256": hashlib.file_digest(apk.open("rb"), "sha256").hexdigest()}
if len(current_corpus['papers']) == 400:
    expansion = json.loads((REPORTS / 'russian-expansion-validation.json').read_text(encoding='utf-8'))
    live = json.loads((REPORTS / 'multidomain-library-check.json').read_text(encoding='utf-8'))
    assert expansion['status'] == live['status'] == 'passed'
    assert expansion['corpus_sha256'] == live['corpus_sha256'] == current_corpus['sha256']
    assert expansion['russian'] == live['russian_count'] == 200
    verification['russian_expansion_validation'] = 'passed'
    verification['current_library_integration'] = 'passed'
    verification['android_smoke_scope'] = 'Historical app navigation checks; current build passed unit tests and compilation'
interface_path = REPORTS / 'interface-check.json'
if interface_path.exists():
    interface = json.loads(interface_path.read_text(encoding='utf-8'))
    assert interface['status'] == 'passed'
    assert interface['corpus_sha256'] == current_corpus['sha256']
    verification['android_interface_version'] = interface['version']
    if interface['apk_sha256'] == verification['apk_sha256']:
        verification['android_smoke_scope'] = 'Current APK: language filters, combined search, continuous reader, metadata, tab state and scroll restoration'
    elif (REPORTS / 'results-refresh-check.json').exists() and json.loads((REPORTS / 'results-refresh-check.json').read_text(encoding='utf-8'))['apk_sha256'] == verification['apk_sha256']:
        refresh = json.loads((REPORTS / 'results-refresh-check.json').read_text(encoding='utf-8'))
        assert refresh['status'] == 'passed'
        assert refresh['previous_interface_apk_sha256'] == interface['apk_sha256']
        verification['application_name'] = refresh['application_name']
        verification['application_version'] = refresh['version']
        verification['android_refresh_check'] = 'passed'
        verification['android_smoke_scope'] = f"Navigation checked on {interface['version']}; current APK: refresh loading, duplicate request guard, unchanged and changed results, connection error recovery"
    else:
        branding = json.loads((REPORTS / 'branding-check.json').read_text(encoding='utf-8'))
        assert branding['status'] == 'passed'
        assert branding['apk_sha256'] == verification['apk_sha256']
        assert branding['previous_interface_apk_sha256'] == interface['apk_sha256']
        verification['application_name'] = branding['application_name']
        verification['application_version'] = branding['version']
        verification['android_smoke_scope'] = f"Navigation checked on {interface['version']}; current APK: compiled app label, shared screen title, compilation and unit tests"
(REPORTS / "verification.json").write_text(json.dumps(verification, indent=2), encoding="utf-8")

files = []
for folder in ("backend", "scripts", "tests", "vendor", "android-app", "reports"):
    for path in (ROOT / folder).rglob("*"):
        if not path.is_file() or any(part in {"__pycache__", ".gradle", ".kotlin", "build"} for part in path.relative_to(ROOT).parts):
            continue
        if folder == "reports" and path.is_relative_to(REPORTS / "runs") and not path.is_relative_to(records_path.parent):
            continue
        if path.name == "local.properties":
            continue
        files.append(path)
for name in ("README.md", "ORIGIN.md", ".gitignore", "requirements.txt", "requirements.lock.txt", "requirements-gpu.lock.txt", "resources.lock.json", "models.lock.json", "data/corpus.json", "data/corpus_stats.json"):
    files.append(ROOT / name)
files += list((DATA / "references").glob("*.json"))
for extra in ("supplements", "evaluation_baseline", "raw/russian"):
    files += [p for p in (DATA / extra).rglob("*") if p.is_file()]
files.append(ROOT / "requirements-corpus.txt")
if (DATA / 'russian_dataset.lock.json').exists():
    files.append(DATA / 'russian_dataset.lock.json')
    for paper in current_corpus['papers']:
        if paper.get('source_dataset') == 'iis-research-team/summarization-dataset':
            folder = (ROOT / paper['source_text']).parent
            files.extend(folder / name for name in ('name.txt', 'abstract.txt', 'text.txt'))
files.append(apk)
manifest = {p.relative_to(ROOT).as_posix(): {"bytes": p.stat().st_size, "sha256": hashlib.file_digest(p.open("rb"), "sha256").hexdigest()} for p in files}
(ROOT / "source_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
files.append(ROOT / "source_manifest.json")
archive = ROOT / "artifacts/NLP-source.zip"
with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as output:
    for path in sorted(set(files)):
        output.write(path, "coursework18/" + path.relative_to(ROOT).as_posix())
print("SOURCE", archive, archive.stat().st_size)
print("APK", apk, apk.stat().st_size)
print(json.dumps(verification, indent=2))
