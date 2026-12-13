"""UI smoke checks on the dedicated Android emulator, with fresh screenshots."""
import argparse
import json
from pathlib import Path
import re
import shlex
import subprocess
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
ADB = Path("C:/Users/georg/AppData/Local/Android/Sdk/platform-tools/adb.exe")
parser = argparse.ArgumentParser()
parser.add_argument("--results-only", action="store_true")
parser.add_argument("--connection-error", action="store_true")
parser.add_argument("--real-answer", action="store_true")
parser.add_argument("--serial", default="emulator-5554")
parser.add_argument("--send-question", action="store_true")
args = parser.parse_args()

def adb(*parts):
    return subprocess.check_output([str(ADB), "-s", args.serial, *parts], stderr=subprocess.STDOUT)

def tree():
    for _ in range(8):
        try:
            adb("shell", "uiautomator", "dump", "/sdcard/coursework18-ui.xml")
            value = ET.fromstring(adb("exec-out", "cat", "/sdcard/coursework18-ui.xml"))
            if any(node.get("package") == "com.nlp.scientificrag" for node in value.iter("node")):
                return value
        except (subprocess.CalledProcessError, ET.ParseError):
            pass
        time.sleep(1)
    raise AssertionError("Scientific RAG is not the active app")

def tap(label, scroll=False):
    candidates = []
    for _ in range(12):
        value = tree()
        candidates = [node for node in value.iter("node") if node.get("text") == label or node.get("content-desc") == label]
        if candidates:
            break
        if scroll:
            viewport = next((n for n in value.iter("node") if n.get("scrollable") == "true"), None)
            if viewport is not None:
                x1, y1, x2, y2 = map(int, re.findall(r"\d+", viewport.get("bounds")))
                x = (x1 + x2) // 2
                adb("shell", "input", "swipe", str(x), str(y2 - (y2-y1)//4),
                    str(x), str(y1 + (y2-y1)//4), "350")
        time.sleep(1)
    if not candidates:
        raise AssertionError(f"UI element missing: {label}")
    node = candidates[0]
    x1, y1, x2, y2 = map(int, re.findall(r"\d+", node.get("bounds")))
    adb("shell", "input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2))
    time.sleep(2)

def screenshot(name):
    destination = ROOT / "reports/screenshots" / name
    destination.parent.mkdir(exist_ok=True)
    destination.write_bytes(adb("exec-out", "screencap", "-p"))
    print("SCREENSHOT", destination.name, flush=True)

def enter_text(text):
    field = next(n for n in tree().iter("node") if n.get("class") == "android.widget.EditText")
    x1, y1, x2, y2 = map(int, re.findall(r"\d+", field.get("bounds")))
    adb("shell", "input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2))
    adb("shell", "input text " + shlex.quote(text.replace(" ", "%s")))
    adb("shell", "input", "keyevent", "4")
    time.sleep(1)
    field = next(n for n in tree().iter("node") if n.get("class") == "android.widget.EditText")
    assert field.get("text") == text

if not args.connection_error:
    for _ in range(12):
        value = tree()
        if any(node.get("text") in ("Подключиться", "Чат", "Эксперименты") for node in value.iter("node")):
            break
        time.sleep(1)
    if any(node.get("text") == "Подключиться" for node in value.iter("node")):
        tap("Подключиться")
        time.sleep(2)
if args.send_question:
    e2e = json.loads((ROOT / "reports/e2e.json").read_text(encoding="utf-8"))
    tap("Новый диалог")
    tap("Статьи")
    enter_text(e2e["response"]["sources"][0]["title"])
    tap("Спросить")
    enter_text(e2e["question"])
    tap("Отправить вопрос")
    source_link = e2e["response"]["sources"][0]["title"]
    for _ in range(20):
        if any(n.get("text") == source_link for n in tree().iter("node")):
            break
        time.sleep(1)
    else:
        screenshot("09-live-chat.png")
        raise AssertionError("Live UI reply did not provide a source")
    screenshot("09-live-chat.png")
    tap(source_link, scroll=True)
    screenshot("10-live-source.png")
    tap("Назад")
elif args.real_answer:
    e2e = json.loads((ROOT / "reports/e2e.json").read_text(encoding="utf-8"))
    tap("История диалогов")
    tap(e2e["question"][:90], scroll=True)
    screenshot("07-real-answer.png")
    tap(e2e["response"]["sources"][0]["title"], scroll=True)
    screenshot("08-cited-source.png")
    tap("Назад")
elif args.connection_error:
    value = tree()
    if not any(node.get("text") == "Подключиться" for node in value.iter("node")):
        tap("Подключение")
    def set_address(address):
        value = tree()
        field = next(n for n in value.iter("node") if n.get("class") == "android.widget.EditText")
        x1, y1, x2, y2 = map(int, re.findall(r"\d+", field.get("bounds")))
        adb("shell", "input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2))
        adb("shell", "input", "keyevent", "123")
        adb("shell", "input", "keyevent", *(["67"] * 80))
        adb("shell", "input", "text", address)
        adb("shell", "input", "keyevent", "4")
    set_address("http://10.0.2.2:1/")
    tap("Подключиться")
    value = tree()
    assert any("Нет связи" in node.get("text", "") for node in value.iter("node")), "Connection error was not displayed"
    screenshot("06-connection-error.png")
    set_address("http://10.0.2.2:38018/")
    tap("Подключиться")
elif args.results_only:
    tap("Эксперименты")
    tap("Обновить результаты")
    time.sleep(2)
    screenshot("05-results.png")
else:
    value = tree()
    if any(node.get("text") == "Подключиться" for node in value.iter("node")):
        tap("Подключиться")
        time.sleep(2)
    tap("Статьи")
    screenshot("02-library.png")
    tap("Читать")
    screenshot("03-reader.png")
    tap("Назад")
    tap("Эксперименты")
    screenshot("04-experiments-empty.png")
    tap("Чат")
    screenshot("00-chat.png")
print("UI smoke check passed", flush=True)
