"""Persistent case definitions. Deletion is reversible; runs keep independent snapshots."""
import json
import threading
import uuid

from settings import CASES, ROOT

STORE = ROOT / "cases.json"
LOCK = threading.RLock()
BUILTINS = {key: {"name": name, "goal": goal, "scenario": key, "builtin": True}
            for key, (name, goal) in CASES.items()}


def read_store():
    if not STORE.exists():
        return {"version": 1, "custom": {}, "deleted": []}
    value = json.loads(STORE.read_text(encoding="utf-8"))
    if value.get("version") != 1 or not isinstance(value.get("custom"), dict) or not isinstance(value.get("deleted"), list):
        raise ValueError("用例文件格式无效，请检查 cases.json")
    return value


def write_store(value):
    temp = STORE.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(STORE)


def catalog(include_deleted=False):
    with LOCK:
        value = read_store()
        definitions = {**BUILTINS, **value["custom"]}
        return {key: definition for key, definition in definitions.items()
                if include_deleted or key not in value["deleted"]}


def deleted_cases():
    with LOCK:
        value = read_store()
        definitions = {**BUILTINS, **value["custom"]}
        return {key: definitions[key]["name"] for key in value["deleted"] if key in definitions}


def validate_case(data):
    if not isinstance(data, dict):
        raise ValueError("用例必须是一个对象")
    def field(name, label, limit, required=True):
        value = data.get(name, "")
        if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
            raise ValueError(f"{label}须为 {'1–' if required else '0–'}{limit} 个字符")
        return value.strip()
    name = field("name", "用例名称", 80)
    goal = field("goal", "用例说明", 500, False)
    scenario = data.get("scenario")
    if scenario not in ("conversation", "memory_crud", "memory_snapshot"):
        raise ValueError("请选择支持的用例类型")
    result = {"name": name, "goal": goal, "scenario": scenario, "builtin": False}
    if scenario == "conversation":
        turns = data.get("turns")
        if not isinstance(turns, list) or not 1 <= len(turns) <= 20:
            raise ValueError("对话须包含 1–20 轮，每轮一行")
        if any(not isinstance(t, str) or not t.strip() or len(t) > 5000 for t in turns):
            raise ValueError("每轮对话须为 1–5000 个字符")
        if sum(len(t) for t in turns) > 20000:
            raise ValueError("全部对话合计不能超过 20000 个字符")
        if data.get("match") not in ("exact", "contains"):
            raise ValueError("请选择完全一致或包含文本")
        result.update(turns=[t.strip() for t in turns], expected=field("expected", "预期回答", 2000), match=data["match"])
        result["goal"] = goal or "执行自定义多轮对话，验证最后一轮回答"
    else:
        initial = field("initial", "初始值", 1000)
        updated = field("updated", "更新值", 1000)
        if initial == updated:
            raise ValueError("初始值和更新值必须不同，才能验证更新行为")
        result.update(initial=initial, updated=updated)
        result["goal"] = goal or ("验证工作记忆写入、更新、读取和删除" if scenario == "memory_crud" else "验证历史快照保留旧值且不影响当前值")
    return result


def create_case(data):
    definition = validate_case(data)
    with LOCK:
        value = read_store()
        if len(value["custom"]) >= 1000:
            raise ValueError("自定义用例数量已达到 1000 个上限")
        if any(d["name"] == definition["name"] for d in catalog().values()):
            raise ValueError("已有同名用例，请换一个名称")
        key = "custom_" + uuid.uuid4().hex
        value["custom"][key] = definition
        write_store(value)
        return key


def set_deleted(key, deleted=True):
    with LOCK:
        value = read_store()
        definitions = {**BUILTINS, **value["custom"]}
        if key not in definitions:
            raise ValueError("用例不存在")
        if deleted and key not in value["deleted"]:
            value["deleted"].append(key)
        elif not deleted and key in value["deleted"]:
            value["deleted"].remove(key)
        write_store(value)


def labels(definitions):
    return {key: [d["name"], d["goal"]] for key, d in definitions.items()}
