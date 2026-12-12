import json
from types import SimpleNamespace

import pytest

import case_store
import conftest
import dashboard
from report import render


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(case_store, "STORE", tmp_path / "cases.json")
    return tmp_path


def conversation(name="自定义对话"):
    return {"name": name, "scenario": "conversation", "turns": ["请记住蓝色", "是什么颜色？"],
            "expected": "蓝色", "match": "contains"}


def test_create_delete_restore_persists_and_does_not_change_builtins(store):
    key = case_store.create_case(conversation())
    assert key.startswith("custom_")
    assert case_store.catalog()[key]["turns"][1] == "是什么颜色？"
    case_store.set_deleted(key)
    assert key not in case_store.catalog()
    assert case_store.deleted_cases()[key] == "自定义对话"
    case_store.set_deleted(key, False)
    assert case_store.catalog()[key]["expected"] == "蓝色"
    case_store.set_deleted("context")
    assert "context" not in case_store.catalog()
    assert "context" in case_store.BUILTINS
    case_store.set_deleted("context", False)
    assert "context" in case_store.catalog()
    assert json.loads(case_store.STORE.read_text(encoding="utf-8"))["version"] == 1


@pytest.mark.parametrize("change", [
    {"name": " "}, {"scenario": "exec"}, {"turns": []}, {"turns": ["x"] * 21},
    {"turns": [" "]}, {"turns": [42]}, {"expected": ""}, {"match": "regex"},
])
def test_invalid_definition_does_not_write_file(store, change):
    with pytest.raises(ValueError):
        case_store.create_case({**conversation(), **change})
    assert not case_store.STORE.exists()


def test_rejects_duplicate_names_and_indistinguishable_memory_values(store):
    case_store.create_case(conversation())
    with pytest.raises(ValueError, match="同名"):
        case_store.create_case(conversation())
    with pytest.raises(ValueError, match="必须不同"):
        case_store.create_case({"name": "存储", "scenario": "memory_crud", "initial": "a", "updated": "a"})


def test_schedule_snapshots_definition_and_history_survives_delete(store, monkeypatch):
    key = case_store.create_case(conversation())
    monkeypatch.setattr(dashboard, "REPORTS", store)
    monkeypatch.setattr(dashboard, "active_run", None)
    # Keep the scheduled task waiting, so we can delete its source definition before execution.
    monkeypatch.setattr(dashboard.threading, "Thread", lambda **_: SimpleNamespace(start=lambda: None))
    run_id = dashboard.schedule("live", [key])
    folder = store / run_id
    case_store.set_deleted(key)
    snapshot = json.loads((folder / ".cases").read_text(encoding="utf-8"))
    assert snapshot[key]["expected"] == "蓝色"
    row = dashboard.state(folder, True)
    assert row["case_labels"][key][0] == "自定义对话"
    assert row["cases"] == [key]
    monkeypatch.setattr(dashboard, "active_run", None)
    with pytest.raises(ValueError, match="未知"):
        dashboard.schedule("live", [key])


def test_custom_memory_values_reach_execution_evidence(store, monkeypatch):
    key = case_store.create_case({"name": "存储", "scenario": "memory_snapshot", "initial": "上海", "updated": "北京"})
    cfg = SimpleNamespace(report_dir=store, demo_catalog=case_store.catalog(), getoption=lambda _: 30)
    monkeypatch.setattr(conftest, "run_phase", lambda *args: True)
    result = conftest.execute_case(cfg, key, [])
    assert result["current"] == "上海"
    assert result["old"] == "北京"
    assert result["definition"]["scenario"] == "memory_snapshot"


def test_cli_history_keeps_custom_case_after_delete(store):
    key = case_store.create_case(conversation())
    (store / ".cases").write_text(json.dumps(case_store.catalog()), encoding="utf-8")
    record = {"status": "已执行", "checks": [{"passed": True}]}
    (store / f"{key}.json").write_text(json.dumps(record), encoding="utf-8")
    (store / "report.html").write_text("report", encoding="utf-8")
    case_store.set_deleted(key)
    row = dashboard.state(store, True)
    assert row["cases"] == [key]
    assert row["case_labels"][key][0] == "自定义对话"
    assert row["records"][key] == record
    assert row["status"] == "已完成"


def test_report_escapes_custom_metadata_and_keeps_definition(store):
    key = case_store.create_case(conversation('<script>alert(1)</script>'))
    definitions = case_store.catalog()
    path = store / "report.html"
    render(path, {}, [], {}, {}, [key], definitions)
    markup = path.read_text(encoding="utf-8")
    assert '<script>alert(1)</script>' not in markup
    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in markup
    assert key in markup
