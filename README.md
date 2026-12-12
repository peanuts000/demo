# Brainary 工作记忆自动化测试平台

一个基于 **Brainary 0.3.0-alpha + TypeScript SDK + Python / pytest** 的本地测试平台。通过网页管理用例、启动测试、查看调用证据和历史报告。

调用链：浏览器 → Python 平台 / pytest → Brainary PoA CLI → TypeScript SDK。Python 负责调度与报告；TypeScript 在 Brainary 的 V8 宿主中执行，不是在 Node.js 中直接运行 SDK。本项目不依赖 Python `brainary-sdk`。

## 环境要求

以下安装步骤使用 **Windows x64 + PowerShell**。项目已在 Windows x64 上运行验证；Linux、macOS 和 Windows ARM64 尚未完成本项目的端到端验证，不保证直接套用这些命令即可运行。

| 组件 | 要求 | 用途 |
| --- | --- | --- |
| Git | 可以执行 `git clone` | 获取源码 |
| Python | 3.11 或以上；包含 pip 和 venv | 平台服务与测试调度 |
| Node.js | 22 或以上；包含 npm | 安装 SDK、编译和检查 TypeScript |
| pytest | 以下步骤安装已验证的 `9.2.0` | Python 测试执行 |
| Brainary 运行时 | **0.3.0-alpha，Windows x64 完整发行包** | 执行 PoA 和工作记忆操作 |
| 模型服务 | 与运行时支持的协议兼容的服务、模型和凭据 | 仅模型会话测试需要真实请求 |

两个 SDK 的版本已在 `ts/package.json` 和 `ts/package-lock.json` 中锁定为 `0.3.0-alpha`，通过 `npm ci` 安装。不要自行替换成 `0.3.0` 或其他版本。

**本仓库不包含 Brainary 运行时，也不包含模型账号或密钥。** 安装 Python / npm 依赖并不能代替安装运行时。

## 从 clone 到启动

### 1. 获取项目并进入仓库根目录

将下面的地址替换为本项目实际的 GitHub 仓库地址。这里假设仓库根目录直接包含 `dashboard.py`、`README.md` 和 `ts/`，即以本项目原 `demo` 文件夹的内容作为仓库内容。

```powershell
git clone https://github.com/YOUR_ACCOUNT/YOUR_REPOSITORY.git brainary-test-platform
Set-Location .\brainary-test-platform
```

除特别说明外，后续命令均从该根目录执行，不依赖特定盘符或上级文件夹名称。

先确认工具可用：

```powershell
python --version
node --version
npm.cmd --version
```

如果 `python` 未指向 Python 3.11 或以上，请先修正安装或 PATH；若使用 Windows Python Launcher，也可用 `py -3.11 -m venv .venv` 创建环境。

### 2. 创建 Python 环境

```powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install "pytest==9.2.0"
```

当前 Python 代码的第三方依赖只有 pytest，其余使用标准库。后续命令直接指定虚拟环境的解释器，无需激活虚拟环境或修改 PowerShell 执行策略。

### 3. 安装并构建 TypeScript 适配器

```powershell
Push-Location .\ts
npm.cmd ci
npm.cmd run build
Pop-Location
```

每一步成功后再继续。构建成功会生成 `ts/dist/adapter.js` 和 `ts/dist/build.json`；这些文件不随 Git 提交，新 clone 的项目必须先构建。

`npm.cmd` 是 Windows 下的 npm 入口，可避免 PowerShell 将 `npm` 解析为受执行策略限制的 `npm.ps1`。

### 4. 准备 Brainary 运行时

向 Brainary 发布方或本项目维护者获取 **0.3.0-alpha Windows x64 完整发行包**。本说明不提供未经确认的二进制下载地址；若无法获取该发行包，可以运行后文的本地回归检查，但无法执行真实 Brainary 场景。

将运行时解压到任意目录，保持发行包结构完整，不能只复制 `brainary.exe`。包内应保留 `bin/`、`brainary-path/`、`brainary-resources/`、`brainary-package.json` 及随包文件。

在当前 PowerShell 中指定可执行文件的**绝对路径**，把示例路径改成自己的实际路径：

```powershell
$env:BRAINARY_BIN = 'C:\tools\brainary-v0.3.0-alpha-windows-x64\bin\brainary.exe'
& $env:BRAINARY_BIN --version
```

预期输出：

```text
brainary 0.3.0-alpha
```

平台不会从 PATH 自动寻找运行时，建议始终设置 `BRAINARY_BIN`。未设置时，代码仅尝试仓库父目录下的 `brainary-v0.3.0-alpha-windows-x64/bin/brainary.exe`，这是兼容旧目录布局的回退路径。

### 5. 配置模型服务

默认配置文件为当前用户目录下的 `.brainary/config.toml`（Windows 为 `%USERPROFILE%\.brainary\config.toml`）。如需使用其他配置目录，在启动前设置 `BRAINARY_HOME`；它指向目录，不是配置文件本身。

下面的命令从运行时发行包复制配置模板，**仅在目标文件不存在时创建**，已有配置不会被覆盖：

```powershell
$brainaryConfigDir = if ($env:BRAINARY_HOME) { $env:BRAINARY_HOME } else { Join-Path $HOME '.brainary' }
$brainaryRuntimeDir = Split-Path (Split-Path $env:BRAINARY_BIN -Parent) -Parent
New-Item -ItemType Directory -Force -Path $brainaryConfigDir | Out-Null
$brainaryConfigFile = Join-Path $brainaryConfigDir 'config.toml'
if (-not (Test-Path -LiteralPath $brainaryConfigFile)) {
    Copy-Item -LiteralPath (Join-Path $brainaryRuntimeDir 'config.example.toml') -Destination $brainaryConfigFile
}
notepad $brainaryConfigFile
```

对于支持 Responses API 的服务，配置示例为：

```toml
model = "YOUR_MODEL_NAME"
model_provider = "custom"

[model_providers.custom]
name = "My model provider"
base_url = "https://YOUR_PROVIDER_HOST/v1"
env_key = "BRAINARY_MODEL_API_KEY"
wire_api = "responses"

[features.code_mode]
enabled = true
```

需要修改的内容：

| 字段 | 含义 |
| --- | --- |
| `model` | 服务商实际提供的模型名称 |
| `model_provider` | 必须对应下方 `[model_providers.custom]` 中的 `custom` |
| `base_url` | 服务商的 API 根地址；是否包含 `/v1` 以服务商说明为准 |
| `env_key` | 保存 API Key 的环境变量名称，**不是密钥内容** |
| `wire_api` | 示例使用 `responses`，服务端必须支持该协议；仅提供 Chat Completions 的端点不能直接套用此示例 |

示例中的模型名和服务地址都是占位符，不可原样用于模型测试。其他协议的配置请以所使用的 Brainary 发行包说明为准。

在**启动平台的同一个 PowerShell 窗口**中设置密钥。可用交互输入，避免把密钥直接写进命令历史：

```powershell
$brainaryCredential = Get-Credential -UserName 'api-key' -Message '在密码框输入模型 API Key'
$env:BRAINARY_MODEL_API_KEY = $brainaryCredential.GetNetworkCredential().Password
Remove-Variable brainaryCredential
```

如果配置文件中的 `env_key` 使用其他名称，请相应修改上述环境变量名。项目不会自动加载 `.env` 文件。

仅运行工作记忆读写和快照测试时，不需要模型 API Key，也不会调用模型；但当前平台预检仍要求存在可解析、包含 `model` 和 `model_provider` 的配置文件，同时需要运行时、Node.js、SDK 和构建产物。

### 6. 启动网页平台

继续在已设置环境变量的 PowerShell 窗口中执行：

```powershell
$env:PYTHONIOENCODING = 'utf-8'
& .\.venv\Scripts\python.exe .\dashboard.py --port 8766 --open
```

浏览器会打开 [本地测试平台](http://127.0.0.1:8766/)。保持终端运行；按 `Ctrl+C` 停止服务。

也可以在同一终端运行 `.\start-platform.cmd`。只有当运行时路径和模型认证已经能被新进程继承时，才适合直接双击该脚本。

上述 `$env:...` 设置只对当前终端及其子进程有效。重新打开终端后，需要重新设置运行时路径、可选的 `BRAINARY_HOME` 和模型密钥，再启动平台。变更配置或环境变量后，应停止旧平台进程并重新启动。

首次进入网页后，打开“运行环境”核对路径、版本和配置，然后先运行“评分规则自检”。这项自检不调用模型；通过后再选择真实场景。工作台默认勾选所有可用场景，**只测试存储时应先清空选择，再勾选两个工作记忆场景**。

服务仅监听 `127.0.0.1`，用于本机访问，不是部署到公网的 Web 服务。

## 测试范围与用例管理

| 内置场景 | 验证内容 | 是否调用模型 |
| --- | --- | --- |
| 多轮上下文 | 同一 `AgentSession` 告知、干扰、追问，记录会话 ID 和回答评分 | 是 |
| 信息更新 | 告知旧编号后更新，判断追问回答使用新值、旧值或其他内容 | 是 |
| 工作记忆读写 | 注册 schema，写入、读取、更新、删除并检查结果 | 否 |
| 工作记忆历史快照 | 按 `snapshot_seq` 读取旧值，检查当前值不受影响 | 否 |

跨进程恢复、会话 fork、显式 compact 暂无等价的当前 TS 适配，界面显示“暂不可用”。`attach_session` 绑定已有会话，不作为旧版跨进程恢复的替代证明。存储接口通过，也不代表模型能主动使用工作记忆。

在“用例工作台”点击 **添加用例**：

- **多轮对话**：每行一轮，共 1–20 轮；填写最后一轮的预期回答，选择“完全一致”（忽略首尾空白）或“包含文本”，均区分大小写。
- **工作记忆读写**：填写不同的初始值和更新值，运行固定的写入、读取、更新和删除流程。
- **工作记忆历史快照**：填写不同的初始值和更新值，额外检查旧快照与当前值。

保存后自动勾选新用例，无需重启或重新构建。网页配置的是现有模板的输入和预期；增加新的 SDK 操作流程需修改 `ts/src/scenarios.ts` 并重新构建。

点击用例右侧的 **删除** 并确认，可将用例移出列表；在 **已删除用例 → 恢复** 中找回。内置用例同样支持删除和恢复。

用例写入仓库根目录的 `cases.json`。该文件不存在时，系统加载内置用例，首次新增或删除时再创建文件。每次运行保存独立的 `.cases` 快照，删除用例不会影响已启动任务和历史报告。备份自定义用例时保留 `cases.json`。

## 命令行检查

以下命令从仓库根目录执行。真实测试需继承前文配置的环境变量。

### 本地回归检查：不调用真实模型或 Brainary 场景

```powershell
& .\.venv\Scripts\python.exe -m pytest test_adapter.py test_case_store.py test_demo.py::test_scoring -q
Push-Location .\ts
npm.cmd test
Pop-Location
```

Python 测试验证调度、用例管理及评分逻辑；TS 测试会先构建，再使用替身接口验证适配器。通过这些检查不等于真实模型和运行时已连通。Python 启动时会收集环境信息，缺少运行时或模型配置不会阻止上述回归检查。

### 仅运行真实存储测试：不调用模型

```powershell
& .\.venv\Scripts\python.exe -m pytest 'test_demo.py::test_live[memory_crud]' 'test_demo.py::test_live[memory_snapshot]' -q -rs
```

如果这两条内置用例已在网页中删除，请先恢复，否则 pytest 不会收集到对应测试。

### 运行当前启用的全部真实场景及评分自检

```powershell
& .\.venv\Scripts\python.exe -m pytest test_demo.py -q -rs
```

此命令包含网页新增且未删除的用例。多轮上下文、信息更新和自定义对话会真实调用已配置的模型服务，并可能产生服务商费用。

如需调整调用超时，可追加 `--call-timeout 180`。默认值为 120 秒，用于 SDK 等待及连续无调用进展的超时控制，不是整个测试套件的总时限。

## 报告与结果判读

每轮测试写入 `reports/<运行时间>/`，网页“运行记录”可查看历史结果，也可直接打开 `report.html`。目录包含场景 JSON、调用证据和 `*.runtime.log`；网页发起的任务还包含 `pytest.log` 等调度记录。

模型场景先执行独立的 `start_session → run → close` 预检。缺少条件、调用错误、超时或接口断言失败不会被当作通过。强制终止时可能无法完成会话清理，应保留错误信息分析。

内置模型场景的“接口断言通过”和“回答正确”是两个维度：模型返回旧编号或其他回答仍可形成有效样本，应同时查看回答评分。自定义多轮对话则将最后一轮是否匹配预期作为通过条件。

内置编号评分接受完整 `DL-` 加 12 位十六进制字符，忽略大小写；多个不同编号、残缺编号、无编号均归为其他回答。单次运行只有少量样本，不能据此推断稳定的模型准确率。

调用过程通过官方 `notify()` 产生带标记的证据，调度器从本轮 root rollout 的 `poa_notify` 事件提取。该日志结构依赖当前运行时版本，升级 Brainary 后需重新验证；它不是服务端会话历史读取接口。

## 常见问题

| 现象 | 检查方法 |
| --- | --- |
| `No module named pytest` 或启动脚本提示缺少 Python 环境 | 在仓库根目录完成 `.venv` 创建和 pytest 安装；用 `.venv` 中的解释器启动 |
| `Node.js 不可用` / 版本不足 | 安装 Node.js 22 或以上并重开终端，确认 `node --version` |
| SDK 未安装或适配器尚未构建 | 在 `ts/` 中执行 `npm.cmd ci`，然后 `npm.cmd run build` |
| TypeScript 构建已过期 | 修改源码、构建脚本或依赖后，在 `ts/` 重新执行 `npm.cmd run build` |
| 运行时版本读取失败 | 检查 `BRAINARY_BIN` 是否为实际 exe 的绝对路径，发行包是否完整，并执行 `& $env:BRAINARY_BIN --version` |
| 无法读取模型配置 | 检查 `BRAINARY_HOME` / 默认配置目录，确认 `config.toml` 语法及 `model`、`model_provider` 字段 |
| 缺少认证环境变量 | 在启动平台的同一终端设置与 `env_key` 同名的变量，停止旧服务后重启 |
| 401 / 403、模型不存在、协议错误或调用超时 | 检查密钥、模型权限、模型名、API 地址、协议与网络；查看本轮报告和运行时日志 |
| 8766 端口已占用 | 关闭旧平台，或用 `--port 8767 --open` 启动并访问对应端口；默认脚本固定使用 8766 |
| 用例显示“未执行”或 pytest 跳过 | 查看报告中的环境阻塞项；跳过不代表真实测试通过 |

## 项目文件与 GitHub 发布

| 路径 | 作用 |
| --- | --- |
| `dashboard.py`、`web/` | 本地 HTTP 服务与网页 |
| `case_store.py` | 用例校验、持久化和恢复 |
| `settings.py` | 环境检查、默认路径和内置场景 |
| `conftest.py`、`test_*.py` | pytest 调度及测试 |
| `scenarios.py`、`evidence.py`、`report.py` | 运行时调用、证据处理和报告 |
| `ts/src/`、`ts/tests/` | TS 适配器源码及回归测试 |
| `ts/package.json`、`ts/package-lock.json` | npm 依赖与锁定版本，必须提交 |
| `ts/build.mjs`、`ts/tsconfig.json` | 构建脚本与类型检查配置，必须提交 |
| `cases.json` | 本地自定义用例及删除状态；按需备份或分享 |
| `reports/` | 本地运行结果，不随源码分发 |

发布时以此目录为仓库根目录，提交源码、网页资源、测试、构建配置、启动脚本、README 和 `.gitignore`。修改本 README 中的 clone 示例为实际仓库地址，并向使用者说明如何获取匹配版本的 Brainary 发行包。

已有 `.gitignore` 会排除 `.venv/`、`ts/node_modules/`、`ts/dist/`、`reports/`、验证缓存、`cases.json`、`.env` 类本地配置和 `.brainary/`。新 clone 使用默认内置用例；本地用例仍保留在自己的电脑上。如需分享自定义用例，请先检查内容，再单独导出或有意纳入版本控制。不要把用户目录中的 Brainary 配置、认证文件、模型密钥或会话日志复制进仓库。模型输入和输出可能包含自己的测试数据，报告按需单独分享。

本项目不会自动下载运行时或配置模型服务。仓库源码、外部运行时和用户模型配置三部分准备齐全后，才能执行完整测试。

## 参考资料

- [Brainary 文档](https://ncn30t7bl7ly.feishu.cn/wiki/VDMLw1giMi9lKJkBfNAc1xFrnbf)
- [Brainary 配置说明](https://ncn30t7bl7ly.feishu.cn/wiki/LBM1wbcwVipMtzk3g5wciQ0jnxf)
- [官方 PoA 模板](https://github.com/Brainary-Team/brainary-poa-template)

外部文档的访问权限及版本可能不同。当前适配以 `0.3.0-alpha` npm 包声明和对应运行时为准；运行时配置示例来自该版本发行包的 `config.example.toml`。
