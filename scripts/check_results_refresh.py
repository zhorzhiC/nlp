"""Check refresh feedback against an isolated local API; no experiments are run."""
import copy
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
ADB = "C:/Users/georg/AppData/Local/Android/Sdk/platform-tools/adb.exe"
SERIAL = "emulator-5582"
APK = ROOT / "artifacts/NLP-debug.apk"
OUT = ROOT / "reports/screenshots/results-refresh"
OUT.mkdir(parents=True, exist_ok=True)
BASE = json.loads((ROOT / "reports/results.json").read_text(encoding="utf-8"))
calls = 0
delay = 0
changed = False
checks = []


class Api(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        global calls
        path = self.path.split("?", 1)[0]
        if path == "/health":
            value = {"status": "ok", "papers": 400}
        elif path == "/api/papers":
            value = {"total": 0, "papers": []}
        elif path == "/api/experiments":
            calls += 1
            time.sleep(delay)
            value = copy.deepcopy(BASE)
            if changed:
                value["generation"][0]["Answer F1"] = .987
        else:
            self.send_error(404)
            return
        body = json.dumps(value).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def adb(*args):
    return subprocess.check_output([ADB, "-s", SERIAL, *args], stderr=subprocess.STDOUT)


def tree():
    for _ in range(4):
        try:
            adb("shell", "uiautomator", "dump", "/sdcard/refresh-check.xml")
            return ET.fromstring(adb("exec-out", "cat", "/sdcard/refresh-check.xml"))
        except (ET.ParseError, subprocess.CalledProcessError):
            time.sleep(.5)
    raise AssertionError("Android UI is unavailable")


def find(label, value=None):
    return next((n for n in (value if value is not None else tree()).iter("node")
                 if n.get("text") == label or n.get("content-desc") == label), None)


def point(node):
    assert node is not None, "Expected UI element is missing"
    x1, y1, x2, y2 = map(int, re.findall(r"\d+", node.get("bounds")))
    return str((x1+x2)//2), str((y1+y2)//2)


def tap(label):
    adb("shell", "input", "tap", *point(find(label)))


def wait_label(label):
    for _ in range(6):
        value = tree()
        if find(label, value) is not None:
            return value
        time.sleep(.25)
    raise AssertionError(f"Missing feedback: {label}")


def screenshot(name):
    (OUT / name).write_bytes(adb("exec-out", "screencap", "-p"))


server = ThreadingHTTPServer(("127.0.0.1", 38019), Api)
threading.Thread(target=server.serve_forever, daemon=True).start()
try:
    for _ in range(50):
        if adb("shell", "getprop", "sys.boot_completed").strip() == b"1":
            break
        time.sleep(1)
    adb("install", "-r", str(APK))
    adb("shell", "am", "force-stop", "com.nlp.scientificrag")
    adb("shell", "am", "start", "-n", "com.nlp.scientificrag/.MainActivity")
    wait_label("Подключиться")
    field = next(n for n in tree().iter("node") if n.get("class") == "android.widget.EditText")
    adb("shell", "input", "tap", *point(field))
    adb("shell", "input", "keyevent", "123")
    adb("shell", "input", "keyevent", *(["67"] * 60))
    adb("shell", "input", "text", "http://10.0.2.2:38019/")
    adb("shell", "input", "keyevent", "4")
    tap("Подключиться")
    wait_label("Эксперименты")
    tap("Эксперименты")
    wait_label("Обновить результаты")

    delay = 6
    button = point(find("Обновить результаты"))
    before = calls
    adb("shell", "input", "tap", *button)
    time.sleep(.3)
    screenshot("01-loading.png")
    for _ in range(3):
        adb("shell", "input", "tap", *button)
    wait_label("Новых результатов нет")
    assert calls == before + 1, "Duplicate refresh requests were submitted"
    screenshot("02-unchanged.png")
    checks += ["Loading feedback and duplicate request guard", "Unchanged results notification"]
    print("PASS loading, duplicate request guard and unchanged notification", flush=True)

    delay = 0
    changed = True
    tap("Обновить результаты")
    wait_label("Результаты обновлены")
    assert find("0.987") is not None
    screenshot("03-updated.png")
    checks.append("Changed results and metrics update notification")
    print("PASS changed results notification and new metrics", flush=True)

    server.shutdown()
    server.server_close()
    tap("Обновить результаты")
    error = "Нет связи с компьютером. Проверьте адрес сервера и подключение."
    wait_label(error)
    assert find("Обновить результаты") is not None
    screenshot("04-error.png")
    checks.append("Connection error displayed and refresh button restored")
    print("PASS connection error and loading recovery", flush=True)

    metadata = json.loads((ROOT / "android-app/app/build/outputs/apk/debug/output-metadata.json").read_text())
    previous = json.loads((ROOT / "reports/interface-check.json").read_text(encoding="utf-8"))
    report = {"status": "passed", "version": metadata["elements"][0]["versionName"],
              "application_name": "NLP", "checks": checks, "test_api": "isolated local HTTP server",
              "apk_sha256": hashlib.file_digest(APK.open("rb"), "sha256").hexdigest(),
              "previous_interface_apk_sha256": previous["apk_sha256"]}
    (ROOT / "reports/results-refresh-check.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
finally:
    server.shutdown()
    server.server_close()
