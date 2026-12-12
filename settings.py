import hashlib
import json
import os
import platform
import shutil
import subprocess
import tomllib
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TS_ROOT = ROOT / "ts"
RUNTIME = Path(os.getenv("BRAINARY_BIN") or
               ROOT.parent / "brainary-v0.3.0-alpha-windows-x64/bin/brainary.exe").resolve()
HOME_DIR = Path(os.getenv("BRAINARY_HOME") or Path.home() / ".brainary").resolve()
DOC = "https://ncn30t7bl7ly.feishu.cn/wiki/VDMLw1giMi9lKJkBfNAc1xFrnbf"
SDK_VERSION = "0.3.0-alpha"
CASES = {
    "context": ("多轮上下文", "同一 TS AgentSession 连续问答，记录实际输入输出并评分；不声称读取宿主历史"),
    "update": ("信息更新", "同一会话先告知旧编号再更新，判断追问使用新值、旧值或其他回答"),
    "memory_crud": ("工作记忆读写", "通过 TS memory API 验证 schema 注册、写入、读取、更新和删除"),
    "memory_snapshot": ("工作记忆历史快照", "读取旧 snapshot_seq，核对旧值保留且不改变当前数据"),
    "resume": ("跨进程恢复", "待适配：新版 attach_session 不等价于旧接口的跨进程同 ID 恢复"),
    "fork": ("会话分支", "待适配：当前 TS SDK 未提供旧版会话 fork 和历史读取接口"),
    "compact": ("上下文压缩", "待适配：当前 TS SDK 未提供显式 compact 和压缩完成记录接口"),
}
UNSUPPORTED = {key: CASES[key][1] for key in ("resume", "fork", "compact")}
ACTIVE_CASES = [key for key in CASES if key not in UNSUPPORTED]
MODEL_CASES = {"smoke", "context", "update"}


def read_config():
    with (HOME_DIR / "config.toml").open("rb") as stream:
        return tomllib.load(stream)


def configured_secret():
    try:
        cfg = read_config()
        provider = cfg.get("model_providers", {}).get(cfg.get("model_provider"), {})
        return os.environ.get(provider.get("env_key", ""), "")
    except (OSError, ValueError):
        return ""


def redact(text):
    secret = configured_secret()
    return text.replace(secret, "[已隐藏]") if secret else text


def build_issues():
    try:
        hashes = json.loads((TS_ROOT / "dist/build.json").read_text(encoding="utf-8"))
        for file, expected in hashes.items():
            if hashlib.sha256((TS_ROOT / file).read_bytes()).hexdigest() != expected:
                return ["TypeScript 构建已过期，请在 ts 目录执行 npm run build"]
    except (OSError, ValueError):
        return ["TypeScript 适配器尚未构建，请在 ts 目录执行 npm ci 和 npm run build"]
    return []


def inspect_environment(require_model=True):
    info = {"Python（调度）": platform.python_version(), "pytest": version("pytest"),
            "调用接口": "TypeScript PoA SDK", "运行时路径": str(RUNTIME),
            "Brainary home": str(HOME_DIR), "接口限制": "会话恢复、fork、compact 尚无等价 TS 适配"}
    issues = []
    node = shutil.which("node")
    try:
        result = subprocess.run([node or "node", "--version"], capture_output=True, timeout=10, check=True)
        info["Node.js"] = result.stdout.decode().strip()
        if int(info["Node.js"].lstrip("v").split(".")[0]) < 22:
            issues.append("需要 Node.js 22 或以上版本")
    except (OSError, ValueError, subprocess.SubprocessError):
        issues.append("Node.js 不可用")
    for package in ("poa-sdk", "wm-sdk"):
        try:
            manifest = json.loads((TS_ROOT / f"node_modules/@brainary/{package}/package.json").read_text(encoding="utf-8"))
            info[f"@brainary/{package}"] = manifest["version"]
            if manifest["version"] != SDK_VERSION:
                issues.append(f"@brainary/{package} 需要锁定为 {SDK_VERSION}")
        except (OSError, ValueError, KeyError):
            issues.append(f"@brainary/{package} 未安装，请在 ts 目录执行 npm ci")
    issues.extend(build_issues())
    try:
        result = subprocess.run([RUNTIME, "--version"], capture_output=True, timeout=10, check=True)
        info["运行时"] = result.stdout.decode().strip()
        if info["运行时"] != "brainary 0.3.0-alpha":
            issues.append("当前适配器验证目标为 brainary 0.3.0-alpha，请检查 BRAINARY_BIN")
    except (OSError, subprocess.SubprocessError):
        issues.append("运行时版本读取失败")
    try:
        config = read_config()
        info["配置模型"] = config["model"]
        provider = config["model_provider"]
        info["模型服务"] = provider
        key = config.get("model_providers", {}).get(provider, {}).get("env_key")
        if require_model and key and not os.environ.get(key):
            issues.append(f"当前进程缺少认证环境变量 {key}（影响模型会话测试）")
    except (KeyError, OSError, ValueError) as exc:
        issues.append(f"无法读取模型配置（{type(exc).__name__}）")
    return info, issues
