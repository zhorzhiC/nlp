"""Android smoke check for experiments, using a dedicated emulator.

Pass --compare to include three real local-model answers. No cloud calls.
"""
import argparse
import json
from pathlib import Path
import re
import shlex
import subprocess
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--serial", default="emulator-5562")
parser.add_argument("--compare", action="store_true")
parser.add_argument("--comparison-only", action="store_true", help="Skip already verified saved-results screens")
args = parser.parse_args()
ADB = "C:/Users/georg/AppData/Local/Android/Sdk/platform-tools/adb.exe"
OUTPUT = ROOT / "reports/screenshots/experiments-1.3"
OUTPUT.mkdir(parents=True, exist_ok=True)


def adb(*parts):
    return subprocess.check_output([ADB, "-s", args.serial, *parts], stderr=subprocess.STDOUT, timeout=45)


def tree():
    adb("shell", "uiautomator", "dump", "/sdcard/experiments-check.xml")
    return ET.fromstring(adb("exec-out", "cat", "/sdcard/experiments-check.xml"))


def matches(value, text):
    return [n for n in value.iter("node") if n.get("text") == text or n.get("content-desc") == text]


def bounds(node):
    return tuple(map(int, re.findall(r"\d+", node.get("bounds"))))


def scroll(value, up=False):
    lists = [n for n in value.iter("node") if n.get("scrollable") == "true"]
    if not lists:
        time.sleep(.5)
        return
    node = max(lists, key=lambda n: bounds(n)[3] - bounds(n)[1])
    x1, y1, x2, y2 = bounds(node)
    x = (x1 + x2) // 2
    start, end = y2 - (y2-y1)//5, y1 + (y2-y1)//5
    if up:
        start, end = end, start
    adb("shell", "input", "swipe", str(x), str(start), str(x), str(end), "350")
    time.sleep(.5)


def seek(text, up=False, count=1):
    for _ in range(15):
        value = tree()
        found = matches(value, text)
        if len(found) >= count:
            return value, found[-1]
        scroll(value, up)
    raise AssertionError(f"Missing {text}")


def tap(text, up=False, count=1):
    _, node = seek(text, up, count)
    x1, y1, x2, y2 = bounds(node)
    adb("shell", "input", "tap", str((x1+x2)//2), str((y1+y2)//2))
    time.sleep(1)


def capture(name):
    (OUTPUT / f"{name}.png").write_bytes(adb("exec-out", "screencap", "-p"))
    print("SCREENSHOT", name, flush=True)


if not args.comparison_only:
    adb("shell", "am", "start", "-n", "com.nlp.scientificrag/.MainActivity")
    value = tree()
    if matches(value, "Подключиться"):
        tap("Подключиться")
        for _ in range(25):
            value = tree()
            if matches(value, "Чат"):
                break
            time.sleep(1)
        assert matches(value, "Чат"), "Connection failed"
    tap("Эксперименты")
    tap("Аналитика")
    seek("Разбор сохранённого теста")
    seek("Подробности метода")
    capture("01-analytics-overview")
    seek("Причины отказа")
    capture("02-refusal-analytics")
    seek("Качество по типам вопросов")
    capture("03-question-types")
    tap("Результаты")
    tap("Что означают метрики?")
    seek("Recall@k — доля эталонных абзацев, найденная среди первых k уникальных абзацев.")
    capture("04-metric-guide")
    tap("Скрыть пояснения метрик", up=True)
    seek("Качество поиска · Dev")
    tap("3")
    seek("nDCG@3")
    capture("05-depth-3")
    tap("10", up=True)
    seek("nDCG@10")
    capture("06-depth-10")
    tap("Сравнить методы")
    seek("Вопрос для сравнения")
    capture("07-compare-controls")

if args.compare:
    # The check explicitly selects local Qwen so no paid provider can be used.
    seek("Вопрос для сравнения", up=True)
    tap("Выбрать модель", up=True)
    tap("Qwen2.5 3B")
    report = json.loads((ROOT / "reports/results.json").read_text(encoding="utf-8"))
    records = json.loads(Path(report["records_path"]).read_text(encoding="utf-8"))
    case = min((r for r in records if r["method"] == "hybrid" and not r["generation"]["unanswerable"]
                and not r["generation"].get("generation_error")), key=lambda r: len(r["question"]))
    value = tree()
    field = next(n for n in value.iter("node") if n.get("class") == "android.widget.EditText")
    x1, y1, x2, y2 = bounds(field)
    adb("shell", "input", "tap", str((x1+x2)//2), str((y1+y2)//2))
    adb("shell", "input", "keycombination", "113", "29")
    adb("shell", "input", "keyevent", "67")
    adb("shell", "input text " + shlex.quote(case["question"].replace(" ", "%s")))
    value = tree()
    entered = next(n.get("text") for n in value.iter("node") if n.get("class") == "android.widget.EditText")
    # Android 37 occasionally repeats the first shifted character from input text.
    if entered == case["question"][0] + case["question"]:
        adb("shell", "input", "keycombination", "113", "122")
        adb("shell", "input", "keyevent", "112")
    adb("shell", "input", "keyevent", "4")
    assert matches(tree(), case["question"]), "Question was not entered exactly"
    tap("Сравнить методы", count=2)
    for _ in range(100):
        value = tree()
        if not matches(value, "Сравниваем три метода…"):
            break
        time.sleep(1)
    seek(case["question"])
    seek("Найденные фрагменты (5)")
    capture("08-real-comparison")
    tap("Найденные фрагменты (5)")
    seek("Открыть в статье")
    capture("09-found-fragments")
    tap("Открыть в статье")
    seek("Статья")
    capture("10-source-reader")
    adb("shell", "input", "keyevent", "4")

print("EXPERIMENTS_UI_OK", flush=True)
(ROOT / "reports/comparison-ui-check.json").write_text(json.dumps({
    "version": "1.3.0", "status": "passed", "serial": args.serial,
    "real_local_comparison": args.compare,
    "screenshots": [str(p.relative_to(ROOT)) for p in sorted(OUTPUT.glob("*.png"))]
}, ensure_ascii=False, indent=2), encoding="utf-8")
