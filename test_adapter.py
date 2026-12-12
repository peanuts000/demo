import json
from types import SimpleNamespace

import pytest

import case_store
import dashboard
import settings
from conftest import execute_case
from scenarios import extract_result


def test_protocol_accepts_only_tagged_tool_result():
    payload = {"case": "context", "status": "已执行"}
    text = "BRAINARY_TEST_RESULT:" + json.dumps(payload)
    assert extract_result({"type": "custom_tool_call_output", "output": [
        {"type": "input_text", "text": text}]}) == payload
    assert extract_result({"type": "agent_message", "text": text}) is None
    assert extract_result({"type": "custom_tool_call_output", "output": [
        {"type": "input_text", "text": json.dumps(payload)}]}) is None


def test_unavailable_case_keeps_explicit_evidence(tmp_path):
    config = SimpleNamespace(report_dir=tmp_path, getoption=lambda _: 30)
    result = execute_case(config, "fork", [])
    assert result["status"] == "接口不支持"
    assert result["calls"] == []
    assert json.loads((tmp_path / "fork.json").read_text(encoding="utf-8")) == result


def test_dashboard_rejects_unsupported_cases(tmp_path, monkeypatch):
    # Local UI deletions must not change this regression test's input catalog.
    monkeypatch.setattr(case_store, "STORE", tmp_path / "cases.json")
    with pytest.raises(ValueError, match="等价 TS 接口"):
        dashboard.schedule("live", ["resume"])


def test_model_key_does_not_block_memory_checks(monkeypatch):
    monkeypatch.setattr(settings, "read_config", lambda: {
        "model": "test", "model_provider": "test", "model_providers": {
            "test": {"env_key": "BRAINARY_MIGRATION_TEST_MISSING_KEY"}}})
    monkeypatch.delenv("BRAINARY_MIGRATION_TEST_MISSING_KEY", raising=False)
    assert any("MISSING_KEY" in issue for issue in settings.inspect_environment(True)[1])
    assert not any("MISSING_KEY" in issue for issue in settings.inspect_environment(False)[1])
