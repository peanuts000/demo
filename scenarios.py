"""pytest → Brainary PoA CLI → 官方 TypeScript SDK；Python 仅调度与保存证据。"""
import json
import os
import secrets
import subprocess
import sys
import threading
import time
from pathlib import Path

from settings import HOME_DIR, RUNTIME, TS_ROOT, UNSUPPORTED, redact


def new_code():
    return "DL-" + secrets.token_hex(6).upper()


def save(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def extract_result(event):
    """Only accept the PoA tool's explicit result block, never agent text or arbitrary JSON."""
    if event.get("type") != "custom_tool_call_output":
        return None
    for block in event.get("output", []):
        if block.get("type") != "input_text":
            continue
        text = block.get("text", "")
        if text.startswith("BRAINARY_TEST_RESULT:"):
            value = json.loads(text[len("BRAINARY_TEST_RESULT:"):])
            if isinstance(value, dict):
                return value
    return None


def stop_tree(proc):
    if proc.poll() is None and os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    if proc.poll() is None:
        proc.kill()
    proc.wait()


def execute(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    case = data["case"]
    if case in UNSUPPORTED:
        data.update(status="接口不支持", error=UNSUPPORTED[case])
        save(path, data)
        return False
    work = path.parent / "workspace" / case
    package = work / "poa"
    package.mkdir(parents=True, exist_ok=False)
    data.update(pid=os.getpid(), adapter="TypeScript PoA SDK 0.3.0-alpha")
    bundle = (TS_ROOT / "dist/adapter.js").read_text(encoding="utf-8")
    (package / "main.js").write_text(bundle + "\nawait BrainaryTests.main(" + json.dumps(data, ensure_ascii=True) + ");\n", encoding="utf-8")
    (package / "manifest.toml").write_text(
        '[poa]\nnamespace = "graduation_tests"\nname = "memory_tests"\nversion = "0.3.0"\n'
        'runtime = "codex-v8"\npoa_api_version = 1\nentry = "main.js"\n', encoding="utf-8")
    args = [str(RUNTIME), "-a", "never", "poa", str(package), "--json", "--skip-git-repo-check",
            "-C", str(work), "-s", "read-only",
            "-c", "features.code_mode.enabled=true",
            "-c", "features.multi_agent_v3.enabled=true", "-c", "suppress_unstable_features_warning=true"]
    env = dict(os.environ, BRAINARY_HOME=str(HOME_DIR))
    results = []
    thread_ids = []
    stream_errors = []
    log_path = path.with_suffix(".runtime.log")
    rollout = None
    offset = 0
    timeout = data.get("call_timeout", 120)
    deadline = time.monotonic() + timeout
    timed_out = False
    with subprocess.Popen(args, cwd=work, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          encoding="utf-8", errors="replace") as proc:
        def consume():
            try:
                with log_path.open("w", encoding="utf-8") as log:
                    for line in proc.stdout:
                        clean = redact(line)
                        log.write(clean)
                        log.flush()
                        try:
                            event = json.loads(clean)
                            if event.get("type") == "thread.started":
                                thread_ids.append(event["thread_id"])
                            value = extract_result(event)
                            if value and value.get("case") == case:
                                results.append(value)
                        except (ValueError, TypeError, AttributeError):
                            continue
            except Exception as exc:
                stream_errors.append(str(exc))
        reader = threading.Thread(target=consume, daemon=True)
        reader.start()
        def checkpoint():
            nonlocal rollout, offset, data, deadline
            if rollout is None and thread_ids:
                rollout = next((HOME_DIR / "sessions").rglob(f"*-{thread_ids[0]}.jsonl"), None)
            if rollout is None:
                return
            try:
                with rollout.open("rb") as stream:
                    stream.seek(offset)
                    for line in stream:
                        if not line.endswith(b"\n"):
                            break
                        offset += len(line)
                        event = json.loads(line)
                        payload = event.get("payload", {})
                        content = payload.get("text", "")
                        if (event.get("type") != "event_msg" or payload.get("type") != "poa_notify"
                                or not content.startswith("BRAINARY_TEST_CHECKPOINT:")):
                            continue
                        record = json.loads(redact(content[len("BRAINARY_TEST_CHECKPOINT:"):]))
                        if record.get("case") != case:
                            continue
                        data = record
                        data["runtime_pid"] = proc.pid
                        data["root_thread_id"] = thread_ids[0]
                        save(path, data)
                        deadline = time.monotonic() + timeout
            except (OSError, ValueError):
                return
        try:
            while proc.poll() is None:
                checkpoint()
                if time.monotonic() >= deadline:
                    timed_out = True
                    stop_tree(proc)
                    break
                time.sleep(0.1)
        finally:
            if proc.poll() is None:
                stop_tree(proc)
            reader.join(timeout=10)
            checkpoint()
        if results:
            data = results[-1]
        if timed_out:
            data.update(status="调用超时", error=f"连续 {timeout} 秒没有新的 SDK 调用证据；已停止运行时进程树")
        elif proc.returncode != 0 or not results or stream_errors:
            data.update(status="调用错误", error=f"PoA 未正常交付结果（退出码 {proc.returncode}），详见 {log_path.name}")
        data["runtime_pid"] = proc.pid
        if thread_ids:
            data["root_thread_id"] = thread_ids[0]
        save(path, data)
    return data["status"] == "已执行"


if __name__ == "__main__":
    path = Path(sys.argv[1]).resolve()
    try:
        success = execute(path)
    except Exception as exc:
        data = json.loads(path.read_text(encoding="utf-8"))
        data.update(status="调用错误", error=redact(f"{type(exc).__name__}: {exc}")[:1000])
        save(path, data)
        success = False
    sys.exit(0 if success else 1)
