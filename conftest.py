import json
import os
import subprocess
import sys
import time
from pathlib import Path
from datetime import datetime

import pytest

from report import render
from scenarios import new_code, save
from settings import ROOT, MODEL_CASES, UNSUPPORTED, inspect_environment
from case_store import catalog


def pytest_addoption(parser):
    parser.addoption("--platform-report-dir", type=Path, help="平台为本次运行分配的报告目录")
    parser.addoption("--call-timeout", type=int, default=120, help="单次 SDK 调用时限（秒）")
    parser.addoption("--case-catalog", type=Path, help="本轮用例定义快照")


def pytest_configure(config):
    stamp = datetime.now().astimezone().strftime("%Y-%m-%d_%H-%M-%S_%f")
    custom_dir = config.getoption("--platform-report-dir")
    config.report_dir = custom_dir or ROOT / "reports" / stamp
    config.report_dir.mkdir(parents=True, exist_ok=custom_dir is not None)
    config.demo_info, config.demo_issues = inspect_environment()
    config.demo_tests = {}
    config.demo_incomplete = False
    snapshot = config.getoption("--case-catalog")
    config.demo_catalog = json.loads(snapshot.read_text(encoding="utf-8")) if snapshot else catalog()
    if not (config.report_dir / ".cases").exists():
        (config.report_dir / ".cases").write_text(json.dumps(config.demo_catalog, ensure_ascii=False), encoding="utf-8")
    if config.getoption("--call-timeout") <= 0:
        raise pytest.UsageError("--call-timeout 必须大于 0")


def pytest_generate_tests(metafunc):
    if metafunc.function.__name__ == "test_live" and "case" in metafunc.fixturenames:
        metafunc.parametrize("case", [key for key in metafunc.config.demo_catalog if key not in UNSUPPORTED])


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    result = outcome.get_result()
    if result.when == "call" or result.failed or result.skipped:
        item.config.demo_tests[item.nodeid] = result.outcome


def run_phase(path, phase, timeout):
    """即使 SDK 阻塞也保留已返回的调用；无新调用记录才触发超时。"""
    args = [sys.executable, str(ROOT / "scenarios.py"), str(path)]
    with subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as proc:
        previous = None
        deadline = time.monotonic() + timeout + 30
        while proc.poll() is None:
            stamp = path.stat().st_mtime_ns
            if stamp != previous:
                deadline = time.monotonic() + timeout + 30
                previous = stamp
            if time.monotonic() >= deadline:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
                if proc.poll() is None:
                    proc.kill()
                proc.wait()
                data = json.loads(path.read_text(encoding="utf-8"))
                data.update(status="调用超时", error=f"{phase} 阶段连续 {timeout} 秒无调用进展")
                save(path, data)
                return False
            time.sleep(0.1)
        return proc.returncode == 0


def execute_case(config, case, blockers):
    path = config.report_dir / f"{case}.json"
    data = {"case": case, "status": "未执行", "checks": [], "answers": {}, "calls": []}
    data["call_timeout"] = config.getoption("--call-timeout")
    definition = getattr(config, "demo_catalog", {}).get(case)
    if definition:
        data["definition"] = definition
    if case in UNSUPPORTED:
        data.update(status="接口不支持", error=UNSUPPORTED[case])
        save(path, data)
        return data
    if blockers:
        data["error"] = blockers
    else:
        data.update(status="执行中", current=new_code())
        scenario = definition["scenario"] if definition else case
        if scenario == "update" or scenario.startswith("memory_"):
            data["old"] = new_code()
            while data["old"] == data["current"]:
                data["old"] = new_code()
        if definition and "initial" in definition:
            data.update(current=definition["initial"], old=definition["updated"])
    save(path, data)
    if not blockers:
        phases = ["start"]
        for phase in phases:
            ok = run_phase(path, phase, config.getoption("--call-timeout"))
            data = json.loads(path.read_text(encoding="utf-8"))
            if not ok:
                if data["status"] == "执行中":
                    data.update(status="调用错误", error=f"{phase} 子进程异常退出")
                break
        else:
            data["status"] = "已执行"
        save(path, data)
    return data


@pytest.fixture(scope="session")
def live(request):
    config = request.config
    _, base_issues = inspect_environment(require_model=False)
    model_issues = config.demo_issues.copy()
    smoke_checked = False
    def execute(case):
        nonlocal smoke_checked
        issues = base_issues
        if case in MODEL_CASES or config.demo_catalog.get(case, {}).get("scenario") == "conversation":
            if not smoke_checked:
                smoke = execute_case(config, "smoke", model_issues)
                if not model_issues and (smoke["status"] != "已执行" or not smoke["checks"] or
                                         not all(c["passed"] for c in smoke["checks"])):
                    model_issues.append("真实调用链预检失败，详见 smoke.json")
                smoke_checked = True
            issues = model_issues
        result = execute_case(config, case, issues)
        if issues:
            config.demo_incomplete = True
            pytest.skip("；".join(issues))
        assert result["status"] == "已执行", result.get("error", result["status"])
        assert result["checks"], "未产生接口验证断言"
        assert all(c["passed"] for c in result["checks"]), result["checks"]
    return execute


def pytest_sessionfinish(session, exitstatus):
    cfg = session.config
    records = {file.stem: json.loads(file.read_text(encoding="utf-8"))
               for file in cfg.report_dir.glob("*.json")}
    report = cfg.report_dir / "report.html"
    selected = [item.callspec.params["case"] for item in session.items
                if hasattr(item, "callspec") and "case" in item.callspec.params]
    render(report, cfg.demo_info, cfg.demo_issues, records, cfg.demo_tests, selected, cfg.demo_catalog)
    reporter = cfg.pluginmanager.getplugin("terminalreporter")
    if reporter:
        reporter.write_line(f"HTML: {report}")
    if exitstatus == 0 and cfg.demo_incomplete:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
