import json
from html import escape

from settings import CASES, DOC


def pre(value):
    return "<pre>" + escape(json.dumps(value, indent=2, ensure_ascii=False)) + "</pre>"


def render(path, info, issues, records, tests, selected=None, definitions=None):
    sections = []
    rows = []
    counts = {"完成": 0, "异常": 0, "未执行": 0}
    cases = {k: (d["name"], d["goal"]) for k, d in definitions.items()} if definitions is not None else CASES
    for case, (title, goal) in cases.items():
        if selected is not None and case not in selected:
            continue
        item = records.get(case, {})
        status = item.get("status", "未执行")
        bucket = "完成" if status == "已执行" else "未执行" if status.startswith("未执行") or status == "接口不支持" else "异常"
        counts[bucket] += 1
        checks = item.get("checks", [])
        interface = "未判定"
        if any(not check["passed"] for check in checks):
            interface = "未通过"
        elif item.get("history_verified"):
            interface = "历史核验通过"
        elif bucket == "完成" and checks:
            interface = "通过"
        answers = item.get("answers", {})
        effect = "；".join(f'{label}：{a["score"]}（{a["seconds"]:.3f} 秒）' for label, a in answers.items())
        if case == "compact" and "compression_confirmed" in item:
            if not item["compression_confirmed"] and bucket == "完成" and interface == "通过":
                interface = "请求已返回，完成未确认"
            effect += " · " + ("纳入配对比较" if item.get("comparable") else "未纳入配对比较")
        if not effect:
            effect = "仅检验会话历史" if case == "fork" and bucket == "完成" else "无样本"
        rows.append(f'<tr><th><a href="#{escape(case)}">{escape(title)}</a></th><td>{escape(status)}</td>'
                    f'<td>{interface}</td><td>{escape(effect)}</td></tr>')
        sections.append(f'<section id="{escape(case)}"><h2>{escape(title)}</h2><p>{escape(goal)}</p>'
                        f'<a href="{DOC}">文档 · Brainary v0.3 SDK</a>'
                        f'<details><summary>查看调用、会话 ID 与判分证据</summary>{pre(item)}</details></section>')
    resumed = records.get("resume", {}).get("answers", {}).get("恢复后回答")
    resume_rate = ("1/1" if resumed["score"] == "命中编号" else "0/1") if resumed else "无有效回答"
    self_check = selected == [] and any("test_scoring" in t for t in tests)
    header = ("评分规则自检 · " + str(sum(v == "passed" for v in tests.values())) +
              f"/{len(tests)} 项通过") if self_check else " · ".join(f"{n} {k}" for k, n in counts.items())
    style = """body{font:16px/1.6 system-ui,sans-serif;margin:32px auto;max-width:1080px;padding:0 20px;color:#172526}
    h1{line-height:1.25}h2{font-size:1.15em}a{color:#116364}table{width:100%;border-collapse:collapse}
    th,td{padding:.65em;text-align:left;border-bottom:1px solid #ccd8d6;vertical-align:top}
    section{padding:12px 0;border-bottom:1px solid #ccd8d6}summary{cursor:pointer;color:#116364}
    pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f2f6f5;padding:12px}.scroll{overflow:auto}"""
    markup = (f'<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
              f'<meta name="viewport" content="width=device-width, initial-scale=1"><title>Brainary 工作记忆测试报告</title>'
              f'<style>{style}</style><main><h1>Brainary 会话与工作记忆测试</h1>'
              f'<p>{escape(path.parent.name)} · {header}</p>'
              + ('' if self_check else f'<p>恢复后追问命中率：{resume_rate}　｜　可比较压缩样本：{int(bool(records.get("compact", {}).get("comparable")))}</p>') +
              '<div class="scroll"><table><thead><tr><th>场景</th><th>执行状态</th><th>接口行为</th><th>记忆效果</th>'
              f'</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
              f'<section><h2>运行环境与预检</h2>{pre(info)}{pre(issues) if issues else ""}'
              f'<details><summary>真实调用链预检</summary>{pre(records.get("smoke", {}))}</details></section>'
              f'{"".join(sections)}<section><h2>pytest 结果</h2>{pre(tests)}</section></main></html>')
    path.write_text(markup, encoding="utf-8")
