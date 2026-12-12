"""评分与历史解析仅使用本次实验产生的消息。"""
import re
from dataclasses import asdict, is_dataclass
from enum import Enum


def score(answer, current, old=None):
    codes = set(re.findall(r"(?<![A-Z0-9_-])DL-[A-F0-9]{12}(?![A-Z0-9_-])",
                           answer.upper()))
    if codes == {current}:
        return "使用新值" if old else "命中编号"
    if old and codes == {old}:
        return "仍用旧值"
    return "其他回答"


def plain(value):
    if isinstance(value, Enum):
        return value.value
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json", by_alias=True)
    if is_dataclass(value):
        value = asdict(value)
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    if value is None or isinstance(value, (str, float, int, bool)):
        return value
    raise TypeError(f"无法解析 SDK 返回类型 {type(value).__name__}")


def history(response):
    payload = plain(response)
    thread = payload.get("thread", payload)
    if not isinstance(thread, dict) or not isinstance(thread.get("turns"), list):
        raise ValueError("read(include_turns=True) 缺少可解析的 turns")
    messages, compactions = [], []
    for turn in thread["turns"]:
        for item in turn["items"]:
            if item["type"] == "userMessage":
                body = "".join(part["text"] for part in item["content"] if part["type"] == "text")
                messages.append(["user", body])
            elif item["type"] == "agentMessage":
                messages.append(["assistant", item["text"]])
            elif item["type"] == "contextCompaction" and turn["status"] == "completed":
                compactions.append([turn["id"], item["id"]])
    return {"id": thread["id"], "messages": messages, "completed_compactions": compactions}
