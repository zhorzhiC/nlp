"""Exercise the installed model selector against the live coursework server."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time
import xml.etree.ElementTree as ET
import httpx

ROOT = Path(__file__).resolve().parents[1]
ADB = "C:/Users/georg/AppData/Local/Android/Sdk/platform-tools/adb.exe"
SERIAL = "emulator-5582"
PACKAGE = "com.nlp.scientificrag"
OUT = ROOT / "reports/screenshots/model-selection-1.2"
OUT.mkdir(parents=True, exist_ok=True)
checks = []

def adb(*args):
    return subprocess.check_output([ADB, "-s", SERIAL, *args], stderr=subprocess.STDOUT, timeout=30)

def tree():
    for _ in range(4):
        try:
            adb("shell", "uiautomator", "dump", "/sdcard/model-check.xml")
            return ET.fromstring(adb("exec-out", "cat", "/sdcard/model-check.xml"))
        except (ET.ParseError, subprocess.CalledProcessError):
            time.sleep(.5)
    raise AssertionError("Android UI unavailable")

def locate(label, value=None):
    return [n for n in (value if value is not None else tree()).iter("node")
            if n.get("text") == label or n.get("content-desc") == label]

def click(node):
    x1, y1, x2, y2 = map(int, re.findall(r"\d+", node.get("bounds")))
    adb("shell", "input", "tap", str((x1+x2)//2), str((y1+y2)//2))
    time.sleep(.5)

def tap(label):
    nodes = locate(label)
    assert nodes, f"Missing UI element: {label}"
    click(nodes[-1])

def wait_for(label, seconds=30):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = tree()
        if locate(label, value): return value
        time.sleep(1)
    raise AssertionError(f"UI timeout: {label}")

def type_text(text, replace=False):
    field = next(n for n in tree().iter("node") if n.get("class") == "android.widget.EditText")
    click(field)
    if replace:
        adb("shell", "input", "keyevent", "KEYCODE_MOVE_END")
        adb("shell", "input", "keyevent", *(["KEYCODE_DEL"] * (len(field.get("text", "")) + 4)))
    adb("shell", "input", "text", text.replace(" ", "%s"))
    adb("shell", "input", "keyevent", "KEYCODE_BACK")
    time.sleep(.3)

def record(name):
    checks.append(name)
    print("PASS", name, flush=True)

def screenshot(name):
    (OUT / name).write_bytes(adb("exec-out", "screencap", "-p"))

def main():
    apk = ROOT / "artifacts/NLP-debug.apk"
    adb("install", "-r", str(apk))
    adb("reverse", "tcp:38018", "tcp:38018")
    adb("shell", "am", "force-stop", PACKAGE)
    adb("shell", "am", "start", "-n", PACKAGE + "/.MainActivity")
    wait_for("Подключиться")
    type_text("http://127.0.0.1:38018", replace=True)
    tap("Подключиться")
    wait_for("Выбрать модель")
    tap("Выбрать модель")
    value = wait_for("Qwen3.6 35B")
    for name in ("Qwen2.5 3B", "DeepSeek V4.1 Flash", "AliceAI", "Qwen3.6 35B"):
        assert locate(name, value)
    screenshot("01-model-menu.png")
    record("All four models appear in the selector")
    tap("DeepSeek V4.1 Flash")
    record("Cloud DeepSeek selected")
    adb("shell", "am", "force-stop", PACKAGE)
    adb("shell", "am", "start", "-n", PACKAGE + "/.MainActivity")
    wait_for("Подключиться")
    tap("Подключиться")
    wait_for("DeepSeek V4.1 Flash")
    record("Selected model survives application restart and reconnection")
    tap("Выбрать модель")
    tap("Qwen2.5 3B")
    wait_for("Qwen2.5 3B")
    screenshot("02-local-qwen.png")
    record("Switching back to the local model works")
    tap("Выбрать модель")
    tap("DeepSeek V4.1 Flash")
    tap("Статьи")
    type_text("Sentence Simplification with Memory-Augmented")
    wait_for("Спросить")
    tap("Спросить")
    type_text("Which automatic evaluation metrics are used?")
    tap("Отправить вопрос")
    deadline = time.monotonic() + 150
    while time.monotonic() < deadline:
        value = tree()
        if any("BLEU" in n.get("text", "") and "SARI" in n.get("text", "") for n in value.iter("node")):
            break
        time.sleep(1)
    else:
        screenshot("error-live-answer.png")
        raise AssertionError("Live cloud answer did not arrive")
    screenshot("03-deepseek-answer.png")
    with httpx.Client(base_url="http://127.0.0.1:38018", timeout=15, trust_env=False) as client:
        conversation = client.get("/api/conversations").json()[0]
        messages = client.get(f'/api/conversations/{conversation["id"]}').json()
        reply = messages[-1]["payload"]
        assert messages[-2]["payload"]["answer"] == "Which automatic evaluation metrics are used?"
        assert reply["model_id"] == "deepseek-v4.1-flash" and reply["provider"] == "yandex"
        assert not reply["unanswerable"] and reply["sources"]
        for source in reply["sources"]:
            paper = client.get('/api/papers/' + source['paper_id']).json()
            paragraphs = {p['id']: p['text'] for p in paper['paragraphs']}
            normalize = lambda text: re.sub(r'\s+', ' ', text).strip()
            assert normalize(source['quote']) in normalize(' '.join(paragraphs[pid] for pid in source['paragraph_ids']))
    record("Real Android request uses DeepSeek and retains verified article citations in history")
    report = {"status": "passed", "version": "1.2.0", "checks": checks,
              "apk_sha256": hashlib.sha256(apk.read_bytes()).hexdigest(), "live_reply": reply}
    (ROOT / "reports/model-selection-ui-check.json").write_text(json.dumps(report, ensure_ascii=True, indent=2), encoding="utf-8")
    print("Model selector UI check passed", flush=True)

if __name__ == "__main__":
    main()
