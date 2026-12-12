"""Local test console. Run with the same interpreter as the pytest suite."""
import argparse
import json
import re
import secrets
import subprocess
import sys
import threading
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener
from xml.etree import ElementTree

from settings import CASES, DOC, ROOT, UNSUPPORTED, inspect_environment
from case_store import catalog, create_case, deleted_cases, labels, set_deleted

REPORTS = ROOT / "reports"
ASSETS = ROOT / "web"
STAMP = "%Y-%m-%d_%H-%M-%S_%f"
RUN_ID = re.compile(r"\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d_\d{6}")
TOKEN = secrets.token_urlsafe(24)
LOCK = threading.Lock()
active_run = None


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_meta(folder, meta):
    temp = folder / ".run.tmp"
    temp.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    temp.replace(folder / ".run")


def state(folder, detail=False):
    managed = (folder / ".run").is_file()
    definitions = read_json(folder / ".cases") if (folder / ".cases").is_file() else None
    meta = read_json(folder / ".run") if managed else {
        "kind": "live", "cases": [k for k in (definitions if definitions is not None else CASES)
                                  if (folder / f"{k}.json").exists()]}
    if definitions is not None:
        meta["case_labels"] = labels(definitions)
    records = {}
    for key in ["smoke", *meta["cases"]]:
        path = folder / f"{key}.json"
        if path.exists():
            records[key] = read_json(path)
    status = meta.get("status")
    report = (folder / "report.html").is_file()
    if status in ("等待执行", "执行中") and folder.name != active_run:
        status = "已中断"
    if not status:
        if not report:
            status = "未完成"
        elif any(r["status"] == "未执行" for r in records.values()):
            status = "未执行"
        elif any(r["status"] != "已执行" or any(not c["passed"] for c in r["checks"])
                 for r in records.values()):
            status = "测试失败"
        else:
            status = "已完成"
    row = {**meta, "id": folder.name, "status": status, "report": report,
           "done": sum(records[k]["status"] not in ("执行中",) for k in meta["cases"] if k in records)}
    if detail:
        row["records"] = records
    return row


def history():
    return [state(d) for d in sorted(REPORTS.iterdir(), reverse=True)
            if d.is_dir() and RUN_ID.fullmatch(d.name)]


def run_tests(folder, meta):
    global active_run
    try:
        meta["status"] = "执行中"
        write_meta(folder, meta)
        nodes = (["test_demo.py::test_scoring"] if meta["kind"] == "self" else
                 [f"test_demo.py::test_live[{key}]" for key in meta["cases"]])
        xml = folder / "pytest.xml"
        command = [sys.executable, "-m", "pytest", "-q", "--platform-report-dir", str(folder),
                   "--case-catalog", str(folder / ".cases"), "--junitxml", str(xml), *nodes]
        with (folder / "pytest.log").open("wb") as out:
            result = subprocess.run(command, cwd=ROOT, stdout=out, stderr=subprocess.STDOUT)
        meta["exit_code"] = result.returncode
        if xml.is_file():
            outcomes = []
            for test in ElementTree.parse(xml).iter("testcase"):
                outcome = next((tag for tag in ("skipped", "failure", "error") if test.find(tag) is not None), "passed")
                outcomes.append({"name": test.get("name"), "result": outcome})
            meta["outcomes"] = outcomes
        outcomes = meta.get("outcomes", [])
        if outcomes and all(o["result"] == "skipped" for o in outcomes):
            meta["status"] = "未执行"
        elif result.returncode == 0 and outcomes:
            meta["status"] = "已完成"
        else:
            meta["status"] = "测试失败"
    except (OSError, ValueError, ElementTree.ParseError) as exc:
        meta.update(status="运行异常", error=str(exc))
    finally:
        with LOCK:
            meta["finished"] = datetime.now().isoformat(timespec="seconds")
            try:
                write_meta(folder, meta)
            finally:
                active_run = None


def schedule(kind, cases):
    global active_run
    if kind not in ("live", "self") or not isinstance(cases, list):
        raise ValueError("运行类型或用例列表无效")
    definitions = catalog()
    if any(not isinstance(k, str) or k not in definitions for k in cases):
        raise ValueError("未知测试用例")
    if kind == "live" and any(k in UNSUPPORTED for k in cases):
        raise ValueError("所选场景尚无等价 TS 接口，请选择可用场景")
    chosen = [k for k in definitions if k in cases] if kind == "live" else []
    if kind == "live" and not chosen:
        raise ValueError("请选择至少一个用例")
    with LOCK:
        if active_run:
            raise RuntimeError("已有任务正在执行")
        folder = REPORTS / datetime.now().strftime(STAMP)
        folder.mkdir()
        (folder / ".cases").write_text(json.dumps({k: definitions[k] for k in chosen}, ensure_ascii=False), encoding="utf-8")
        meta = {"kind": kind, "cases": chosen, "status": "等待执行"}
        write_meta(folder, meta)
        active_run = folder.name
        threading.Thread(target=run_tests, args=(folder, meta), daemon=True).start()
        return folder.name


class Handler(BaseHTTPRequestHandler):
    def send_content(self, code, content, mime):
        if isinstance(content, str):
            content = content.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)

    def json(self, value, code=200):
        self.send_content(code, json.dumps(value, ensure_ascii=False), "application/json; charset=utf-8")

    def allowed_host(self):
        return self.headers.get("Host") in {f"{h}:{self.server.server_port}" for h in ("127.0.0.1", "localhost")}

    def do_GET(self):
        if not self.allowed_host():
            return self.json({"error": "仅接受本机访问"}, 403)
        path = urlsplit(self.path).path
        assets = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                  "/style.css": ("style.css", "text/css")}
        if path in assets:
            name, mime = assets[path]
            return self.send_content(200, (ASSETS / name).read_bytes(), mime + "; charset=utf-8")
        if path == "/api/bootstrap":
            info, issues = inspect_environment()
            return self.json(dict(cases=labels(catalog()), unavailable=UNSUPPORTED,
                                  deleted=deleted_cases(), doc=DOC, info=info, issues=issues, token=TOKEN))
        if path == "/api/runs":
            return self.json(history())
        pieces = path.strip("/").split("/")
        if len(pieces) in (3, 4) and pieces[:2] == ["api", "runs"] and RUN_ID.fullmatch(pieces[2]):
            folder = REPORTS / pieces[2]
            if folder.is_dir():
                if len(pieces) == 3:
                    return self.json(state(folder, True))
                if pieces[3] in ("report.html", "pytest.log") and (folder / pieces[3]).is_file():
                    mime = "text/html" if pieces[3].endswith(".html") else "text/plain"
                    return self.send_content(200, (folder / pieces[3]).read_bytes(), mime + "; charset=utf-8")
        self.json({"error": "未找到"}, 404)

    def do_POST(self):
        if not self.allowed_host() or self.headers.get("X-Run-Token") != TOKEN:
            return self.json({"error": "请刷新本机页面后重试"}, 403)
        if self.path not in ("/api/runs", "/api/cases") and not re.fullmatch(r"/api/cases/[a-z0-9_]+/restore", self.path):
            return self.json({"error": "未找到"}, 404)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 100000:
                raise ValueError("无效请求")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("无效请求")
            if self.path == "/api/cases":
                self.json({"id": create_case(data)}, 201)
            elif self.path.endswith("/restore"):
                set_deleted(self.path.split("/")[3], False)
                self.json({"restored": True})
            else:
                self.json({"id": schedule(data.get("kind"), data.get("cases"))}, 202)
        except ValueError as exc:
            self.json({"error": str(exc)}, 400)
        except RuntimeError as exc:
            self.json({"error": str(exc)}, 409)

    def do_DELETE(self):
        if not self.allowed_host() or self.headers.get("X-Run-Token") != TOKEN:
            return self.json({"error": "请刷新本机页面后重试"}, 403)
        match = re.fullmatch(r"/api/cases/([a-z0-9_]+)", self.path)
        if not match:
            return self.json({"error": "未找到"}, 404)
        try:
            set_deleted(match[1])
            self.json({"deleted": True})
        except ValueError as exc:
            self.json({"error": str(exc)}, 400)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--open", action="store_true", help="在默认浏览器打开平台")
    args = parser.parse_args()
    REPORTS.mkdir(exist_ok=True)
    url = f"http://127.0.0.1:{args.port}/"
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError:
        if not args.open:
            raise
        with build_opener(ProxyHandler({})).open(url + "api/bootstrap", timeout=12) as response:
            if json.load(response).get("doc") != DOC:
                raise SystemExit("端口已由其他服务占用")
        webbrowser.open(url)
        raise SystemExit(0)
    with server:
        print(f"Brainary · {url}", flush=True)
        if args.open:
            webbrowser.open(url)
        server.serve_forever()
