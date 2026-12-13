"""Exercise the 1.1 Android library, reader and navigation on a dedicated emulator."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
ADB = Path("C:/Users/georg/AppData/Local/Android/Sdk/platform-tools/adb.exe")
parser = argparse.ArgumentParser()
parser.add_argument("--serial", default="emulator-5582")
args = parser.parse_args()
APK_METADATA = json.loads((ROOT / "android-app/app/build/outputs/apk/debug/output-metadata.json").read_text(encoding="utf-8"))
APP_VERSION = APK_METADATA["elements"][0]["versionName"]
OUT = ROOT / f"reports/screenshots/interface-{APP_VERSION}"
OUT.mkdir(parents=True, exist_ok=True)
checks = []


def adb(*parts):
    return subprocess.check_output([str(ADB), "-s", args.serial, *parts], stderr=subprocess.STDOUT)


def tree():
    for _ in range(4):
        try:
            adb("shell", "uiautomator", "dump", "/sdcard/interface-check.xml")
            return ET.fromstring(adb("exec-out", "cat", "/sdcard/interface-check.xml"))
        except (subprocess.CalledProcessError, ET.ParseError):
            time.sleep(.5)
    raise AssertionError("Android UI is unavailable")


def texts(value=None):
    return [n.get("text", "") for n in (value if value is not None else tree()).iter("node")]


def locate(label, value=None):
    return next((n for n in (value if value is not None else tree()).iter("node")
                 if n.get("text") == label or n.get("content-desc") == label), None)


def click(node):
    assert node is not None, "UI element missing"
    x1, y1, x2, y2 = map(int, re.findall(r"\d+", node.get("bounds")))
    adb("shell", "input", "tap", str((x1+x2)//2), str((y1+y2)//2))
    time.sleep(.6)


def tap(label):
    node = locate(label)
    assert node is not None, f"UI element missing: {label}"
    click(node)


def screenshot(name):
    (OUT / name).write_bytes(adb("exec-out", "screencap", "-p"))


def record(name):
    checks.append(name)
    print("PASS", name, flush=True)


def search(text):
    field = next(n for n in tree().iter("node") if n.get("class") == "android.widget.EditText")
    click(field)
    adb("shell", "input", "text", text.replace(" ", "%s"))
    adb("shell", "input", "keyevent", "4")
    time.sleep(.5)


def selected(label):
    value = tree()
    target = locate(label, value)
    assert target is not None, label
    parents = {child: parent for parent in value.iter() for child in parent}
    while target is not None:
        if target.get("selected") == "true" or target.get("checked") == "true":
            return True
        target = parents.get(target)
    return False


def open_title(title):
    for _ in range(8):
        value = tree()
        target = locate(title, value)
        if target is not None:
            parents = {child: parent for parent in value.iter() for child in parent}
            while target is not None:
                read = locate("Читать", target)
                if read is not None:
                    click(read)
                    return
                target = parents.get(target)
        adb("shell", "input", "swipe", "500", "1850", "500", "800", "350")
        time.sleep(.5)
    raise AssertionError(f"Article unavailable: {title}")


papers = json.loads((ROOT / "data/corpus.json").read_text(encoding="utf-8"))["papers"]
adb("install", "-r", str(ROOT / "artifacts/Scientific-RAG-debug.apk"))
adb("shell", "am", "force-stop", "com.nlp.scientificrag")
adb("shell", "am", "start", "-n", "com.nlp.scientificrag/.MainActivity")
time.sleep(2)
assert "Подключиться" in texts()
screenshot("01-connection.png")
tap("Подключиться")
for _ in range(12):
    if "Чат" in texts():
        break
    time.sleep(.5)
assert "Задайте вопрос" in texts()
assert not any("локальные модели" in t or "От вопроса" in t for t in texts())
screenshot("02-chat.png")
record("Compact connection and chat screens")

tap("Статьи")
assert all(label in texts() for label in ("Все", "Русский", "Английский"))
screenshot("03-library.png")
tap("Русский")
assert selected("Русский")
search("BERTScore")
assert papers[0]["title"] in texts()
record("Russian language filter combined with search")
tap("Читать")
assert "Аннотация" in texts()
assert not any("PDF, страница" in t or "ORCID:" in t for t in texts())
assert "Сведения о статье" in texts()
assert locate("Открыть оригинал") is not None
screenshot("04-reader-russian.png")
tap("Сведения о статье")
assert any("DOI:" in t for t in texts())
tap("Сведения о статье")
tap("Назад")
assert selected("Русский") and "BERTScore" in texts()
record("Continuous PDF reader, collapsible metadata and saved search")

tap("Очистить поиск")
tap("Английский")
english = next(p for p in papers if p.get("language", "en") == "en")
assert english["title"] in texts()
assert papers[0]["title"] not in texts()
screenshot("05-library-english.png")
tap("Чат")
tap("Статьи")
assert selected("Английский") and english["title"] in texts()
open_title(english["title"])
assert texts().count("Abstract") == 1
assert not any("QASPER ·" in t for t in texts())
screenshot("06-reader-english.png")
tap("Назад")
record("English filter, structured article headings and saved tab state")

tap("Русский")
line_paper = next(p for p in papers if p["paragraphs"][0]["section"] == "Полный текст"
                  and p["paragraphs"][0]["text"] == "Введение"
                  and sum(len(r["text"]) < 100 for r in p["paragraphs"]) > 15)
open_title(line_paper["title"])
assert not any(t == "Полный текст" for t in texts())
assert any(len(t) > 200 for t in texts())
screenshot("07-reader-reflow.png")
tap("Назад")
assert line_paper["title"] in texts(), "Library scrolled away from the opened article"
record("Physical text lines reflow; library scroll position preserved")

tap("Эксперименты")
assert texts().count("Эксперименты") == 2  # One app bar and one navigation label.
assert "Сравнение методов на QASPER" not in texts()
assert not any("Эталоны отделены" in t for t in texts())
screenshot("08-experiments.png")
tap("История диалогов")
screenshot("09-history.png")
tap("Закрыть")
record("Compact experiments and history screens")

report = {"status": "passed", "version": APP_VERSION, "serial": args.serial,
          "checks": checks, "corpus_papers": len(papers),
          "apk_sha256": hashlib.file_digest((ROOT / "artifacts/Scientific-RAG-debug.apk").open("rb"), "sha256").hexdigest(),
          "corpus_sha256": json.loads((ROOT / "data/corpus.json").read_text(encoding="utf-8"))["sha256"],
          "screenshots": str(OUT.relative_to(ROOT)).replace("\\", "/")}
(ROOT / "reports/interface-check.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print("Interface check passed", flush=True)
