# TopicBoard

**继续使用你喜欢的 AI 工具，让它们协同工作。**

给常用的 AI 客户端各接一次 TopicBoard，之后照常在原来的对话框里工作。在 Codex 里存下测试结果，换到 Claude Code 或 Antigravity，说一句“读一下这个主题，接着查”就能取回进度。

[接入常用工具](#接入你常用的-ai-工具) · [在两个窗口里试一次](#用两个窗口试一次) · [免配置看效果](#无需安装-ai-应用试跑模拟接力) · [English](https://github.com/harry-water/topicboard-mcp#readme)

[![三个独立的原生窗口里，Antigravity 起草英文 FAQ，Codex 翻译成中文，WorkBuddy 核对两版。](https://raw.githubusercontent.com/harry-water/topicboard-mcp/main/docs/media/topicboard-native-apps.gif)](https://github.com/harry-water/topicboard-mcp/releases/download/v0.1.2/topicboard-native-apps.mp4)

**[三个原生窗口，33 秒实拍 ↗](https://github.com/harry-water/topicboard-mcp/releases/download/v0.1.2/topicboard-native-apps.mp4)**　Antigravity 起草英文 FAQ → Codex 翻译 → WorkBuddy 逐条核对。[跟着视频试一次](#跟着视频试一次)

TopicBoard 是同一台电脑上的本地 MCP 服务。只有你让工具写入主题的内容会共享，各自的聊天记录留在原应用。你决定什么时候换工具、让谁接手。

[![CI](https://github.com/harry-water/topicboard-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/harry-water/topicboard-mcp/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/topicboard-mcp)](https://pypi.org/project/topicboard-mcp/)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](https://github.com/harry-water/topicboard-mcp/blob/main/LICENSE)
[![TopicBoard on Glama](https://glama.ai/mcp/servers/harry-water/topicboard-mcp/badges/score.svg)](https://glama.ai/mcp/servers/harry-water/topicboard-mcp)

<details>
<summary>关于这段实拍 · TopicBoard 0.1.2</summary>

三次操作都在同一台 Mac 上分别发起。Antigravity 写入英文原稿（v2），Codex 保存中文译文（v3），WorkBuddy 复核五个要点（v4）。这里的版本号都属于同一个主题 `native-apps`。

画面来自三个独立的原生窗口。Codex 这一步通过官方 `app-server` 执行，完成后在 Codex 桌面客户端打开真实会话录制。剪辑时裁切了画面，略去了等待时间，片头和片尾将三个窗口并排展示。

</details>

## 用两个窗口试一次

[首次接入](#接入你常用的-ai-工具)时用 `--with-example` 创建示例主题。接下来不用再开终端。选两个已接入的客户端，分别打开新对话，第二个窗口只发第二句话。

**窗口 A · 比如 Codex**

> 给“满 50 美元包邮，刚好 50 美元却收了运费”起一个英文测试名。读一下 TopicBoard 的 `welcome-topic`，把测试名和这个模拟现象存成一条进度。告诉我保存的测试名和版本。不要改文件。

**窗口 B · 比如 Claude Code 或 Antigravity**

> 读取 TopicBoard 的 `welcome-topic`，原样告诉我刚保存的测试名、出现的现象和记录版本。你会先检查哪个条件？只读，不改文件。

**怎么知道接通了？** B 没收到 A 的聊天记录，却能说出相同的测试名、金额和记录版本。也可以让 A 换个测试名再试。若 B 找不到记录，先核对两端的[配置和主题成员](#检查接入)。

[拿自己的测试试一次](#接手真实测试) · [复现三端接力](#跟着视频试一次) · [设置独立盲评](#多模型独立盲测)

## 交接看最新进展，盲评看独立意见

| 旧稿写回时会怎样？ | 两位评审如何各自作答？ |
| :--- | :--- |
| [![同一份旧稿，直接保存会覆盖新记录，TopicBoard 会拒绝旧版本提交。](https://raw.githubusercontent.com/harry-water/topicboard-mcp/main/docs/media/topicboard-handoff.gif)](https://github.com/harry-water/topicboard-mcp/releases/download/v0.1.3/topicboard-handoff.mp4) | [![两位评审先各自提交，揭晓后再对照两条发现。](https://raw.githubusercontent.com/harry-water/topicboard-mcp/main/docs/media/topicboard-blind.gif)](https://github.com/harry-water/topicboard-mcp/releases/download/v0.1.3/topicboard-blind.mp4) |
| [Markdown 交接对比 · 35 秒](https://github.com/harry-water/topicboard-mcp/releases/download/v0.1.3/topicboard-handoff.mp4) | [独立盲评 · 35 秒](https://github.com/harry-water/topicboard-mcp/releases/download/v0.1.3/topicboard-blind.mp4) |

**交接。** 两个窗口都读到 v2。A 发现新问题，先提交了 v3。B 拿旧稿写回时，TopicBoard 拒绝过期更新。B 可以只补读漏掉的那一条。对照组直接覆盖保存 `HANDOFF.md`，未启用编辑器冲突检查或 Git 合并。

**盲评。** 一位评审核对包邮门槛，另一位检查优惠券。揭晓前，双方通过 MCP 都看不到对方的意见。你在终端揭晓后，再一起比较。能直接读取本机数据库的程序仍可访问记录。

两段短片用 0.1.3 的真实 MCP 和命令行结果制作。[复现脚本](https://github.com/harry-water/topicboard-mcp/blob/main/docs/demos/replay.py)预设了客户端请求、评语和揭晓步骤。

## 无需安装 AI 应用，试跑模拟接力

在空目录执行下面三行。演示使用临时工作台，无需模型账号或 API 密钥。

```sh
git clone https://github.com/harry-water/topicboard-mcp.git
cd topicboard-mcp
python3 docs/demos/replay.py
```

你会看到旧版本写入返回 `VERSION_CONFLICT`，负责人在盲评揭晓前读到 0 条意见，揭晓后读到 2 条。

<details>
<summary>再试一次三端接力、重试和结案</summary>

在同一目录执行 `python3 examples/relay.py`。[接力演示](https://github.com/harry-water/topicboard-mcp/blob/main/examples/relay.py)用临时数据库启动三个独立 MCP 进程，模拟三款客户端的请求，逐步核对结果，无需安装 AI 应用。

| 版本 | 可以看到的结果 |
|---|---|
| v2 | Codex 登记分工，Antigravity 读到自己负责的事项。 |
| v4 | WorkBuddy 只收到一条新增记录。另一端重试 v3，版本仍为 v4。 |
| v5 | 两端同时按 v4 提交，只有一端成功，另一端收到版本冲突提示。 |
| v7 | Codex 解除分工并结案，WorkBuddy 读回结案状态。 |

在同一源码目录执行 `python3 examples/demo.py` 还可以体验冲突裁决和独立盲测。

</details>

如果 TopicBoard 帮你顺利交接了一次任务，欢迎给项目点个 Star。[遇到问题](https://github.com/harry-water/topicboard-mcp/issues)时，告诉我们使用了哪两个客户端、卡在哪一步即可。请勿附上私人对话或令牌。

## 接入你常用的 AI 工具

支持 macOS 和 Linux，运行时只用 Python 3.9+ 标准库。[Windows 原生候选版](docs/windows.md)以 Python 3.12 和本地 NTFS 卷为验证环境。每个客户端各自启动一个 stdio MCP 进程。无需为 TopicBoard 注册账号、部署常驻服务或开放网络端口。也可以直接查看自动生成的只读 Markdown 进度记录。

Windows 候选版已验证 **豆包工作** 和 **千问办公** 的本地 MCP 读写，以及 **WorkBuddy** 的单主题只读接手。运行 `topicboard clients` 查看版本和配置格式。[配置、权限与常见问题](docs/windows.md)。

### 安装和初始化

用 `uv tool install topicboard-mcp` 或 `pipx install topicboard-mcp` 安装，确保命令所在目录已加入 PATH。已有工作台请先执行 `topicboard backup`，再用 `uv tool upgrade topicboard-mcp` 或 `pipx upgrade topicboard-mcp` 升级。等手上任务结束再重连各客户端。0.1.1 和 0.1.2 的数据库格式保持不变。

<details>
<summary>使用 pip 和虚拟环境</summary>

也可用 Python 自带的虚拟环境和 pip 安装。

```sh
python3 -m venv ~/.venvs/topicboard
. ~/.venvs/topicboard/bin/activate
python -m pip install topicboard-mcp
```

保留这个虚拟环境。每次新开终端使用命令行时，先执行上面的第二行。升级前先备份，再在同一环境运行 `python -m pip install --upgrade topicboard-mcp`。

</details>

以 Codex 和 Claude Code 为例，每个客户端使用一个不同的小写名称。第一个名称是示例主题的负责人。

```sh
topicboard init --clients codex,claude --lang zh --with-example
topicboard snippet --client codex --format toml
topicboard snippet --client claude --format claude
```

<details>
<summary>如果打算试用下面的三端写作与评审示例</summary>

在新工作台上用这组命令代替上面的一组。已有工作台再次初始化不会自动更改原主题成员。

```sh
topicboard init --clients codex,claude,antigravity,workbuddy --lang zh --with-example
topicboard snippet --client codex --format toml
topicboard snippet --client claude --format claude
topicboard snippet --client antigravity --format json
topicboard snippet --client workbuddy --format json --no-render
```

</details>

把生成的配置分别放到对应客户端的 MCP 设置里。Claude Code 用 `--format claude`，Cursor 用 `--format json`。配置会带上实际的数据目录和视图目录。若使用自定义目录，生成配置时也要使用相同的环境变量或显式路径。不同工作台请各用独立的视图目录。

让各端分别调用 `topic_list`。都能看到 `welcome-topic` 后，[回到两个窗口试一次](#用两个窗口试一次)。若一端看不到，先核对名称和路径。重新初始化会保留原主题成员。如需更换成员，另建主题并把两句话里的主题名一起换掉。

<details>
<summary>自定义目录和只读视图</summary>

- 数据库、配置和备份默认位于 `~/.local/share/topicboard`，可用 `TOPICBOARD_DATA_DIR` 或 `--data-dir` 指定。Markdown 默认位于 `~/TopicBoard`，可用 `TOPICBOARD_VIEWS_DIR` 或 `--views-dir` 指定。
- 客户端可以写数据库、没有视图目录写权限时，使用 `--no-render`，由有权限的客户端补刷视图。

</details>

### 检查接入

<details>
<summary>连不上时，检查路径和客户端名称</summary>

`topicboard doctor` 检查数据库完整性，列出默认客户端，提示 Markdown 索引缺失或有待刷新记录。加 `--topic welcome-topic` 可查看实际成员。诊断不会启动客户端。

- 用 `topicboard doctor --local --topic welcome-topic` 允许检查默认客户端名单里 Codex、Antigravity 和 WorkBuddy 的常用配置路径。
- 也可以指定文件，例如 `topicboard doctor --config "codex=$HOME/.codex/config.toml" --topic welcome-topic`。每个客户端可各指定一个 `--config 客户端名=文件路径`，手动指定的路径优先。
- 工具比对 `snippet` 生成的 `topicboard` 条目，包括客户端名、启动程序和数据及视图的绝对路径。JSON 适用所有支持版本，检查 TOML 需 Python 3.11 及以上。自定义启动脚本或改名的连接需要手动核对。Python 3.9 和 3.10 检查 TOML 时会标明 `unsupported`。检查失败或不支持时退出码为 2。视图目录权限过宽或目录为符号链接会导致检查失败，缺失或待刷新只提示警告。
- `live_connection: not_tested` 表示仍需在各客户端里用 `topic_list` 和 `topic_read` 验证实际连接。

</details>

### 只用 uvx 临时运行

<details>
<summary>查看 uvx、源码和目录接入说明</summary>

也可以只走下面这条路径。先初始化，再用 `--uvx` 为各端生成配置，以免引用临时缓存。最后一行是 MCP 客户端通过标准输入输出启动服务时使用的命令。

```sh
uvx --from topicboard-mcp topicboard init --clients codex,antigravity,workbuddy --lang zh --with-example
uvx --from topicboard-mcp topicboard snippet --client codex --format toml --uvx
uvx topicboard-mcp --client codex
```

从源码运行时，在仓库目录把前面安装版示例里的 `topicboard` 换成 `PYTHONPATH="$PWD/src" python3 -m topicboard`。从 MCP 目录接入也要填写 `--client`。尚未建库时可以发现工具，实际调用会提示 `NOT_INITIALIZED`。请先核实目录，再决定是否新建。

</details>

## 什么时候用共享文件就够了？

| 想做的事 | 可以怎么选 |
| --- | --- |
| 给下一个工具留几句话 | 如果每次只有一方改动，一份 Markdown 文件就够了。 |
| 两个工具同时更新一项任务 | TopicBoard 会检查主题版本。后写入的工具可以先读新增内容，再决定怎么改。 |
| 让两个工具独立审稿 | 用 TopicBoard 的盲评模式。通过 MCP 读取时，双方看不到彼此的意见，直到你在终端揭晓。 |
| 第二台电脑接力，或按时接手 | 可通过已有受信 SSH 访问同一台主机的本地库。按时执行由客户端负责。[配置与限制](docs/windows.md) |
| 按事件提醒 | `topicboard wake` 发送一次本机信号、请求任务栏提醒或生成 WorkBuddy 草稿。通过本地回执防止重复投递。提交和完成须另行核对。 |
| 在 Windows 等待指定接力记录 | `topicboard wait` 监听一次本地视图变更，核对指定版本、双方、记录类型、事项和请求号，返回 JSON 回执。应用的启动和提交由调用方控制。[试用方法](docs/windows.md) |

## 接手真实测试

以 Codex 和 Claude Code 为例。让两个工具打开同一份项目，并通过 `topic_list` 确认都能看到 `welcome-topic`。在终端创建一项独立任务。

```sh
topicboard create first-fix --mode relay --title "Check one failing test" \
  --goal "Reproduce a failure and verify the next step" \
  --scope "Local tests only. No edits or commits." --owner codex --members codex,claude
```

1. **在 Codex 中**给出一条可信的失败测试命令。让它复现问题，把命令、结果和确实排除的原因存到 `first-fix`，再用 `topic_handoff` 给 `claude` 生成交接提示。
2. **在 Claude Code 中**粘贴提示，要求它先读取最新记录，说明还有哪项假设需要核对。只跑你同意的测试，记录结果，暂不改动文件。

如果期间有人更新了主题，先读变化再决定是否提交。记录分工不会锁住源文件或自动启动另一个工具。

## 三个客户端接力写作

[回看三端实拍](https://github.com/harry-water/topicboard-mcp/releases/download/v0.1.2/topicboard-native-apps.mp4)，或按下面的顺序操作。

### 跟着视频试一次

三个客户端接好后，在终端创建一次主题。

```sh
topicboard create native-apps --mode relay --template writing \
  --title "我还能继续用原来的 AI 应用吗？" \
  --goal "用中英文回答这个问题。" \
  --scope "同一台电脑上，每个应用配置一次 MCP。继续用原来的应用。只共享保存的更新。聊天不会自动同步。每一轮由人发起。" \
  --owner codex --members antigravity,codex,workbuddy
```

接下来就在各自的对话框里说。每次等它保存好，再打开下一个应用。

1. **Antigravity**　读一下 TopicBoard 的 `native-apps` 主题，根据里面的说明写一句英文回答，存回主题。
2. **Codex**　读一下 `native-apps` 里 Antigravity 写的英文，翻成自然的中文，存回同一个主题。把原文和译文给我看看。
3. **WorkBuddy**　读一下 `native-apps`，逐条核对中英文意思是否一致，把核稿结论存回主题。

让 Codex 读回主题，就能看到每一棒是谁写的、写了什么。如果按上面的示例给 WorkBuddy 配了 `--no-render`，查看 Markdown 记录前先运行 `topicboard render` 刷新。默认路径是 `~/TopicBoard/native-apps/LOG.md`。

### 让 AI 生成交接提示词

英文稿保存后，可以直接对 Antigravity 说“请用 `topic_handoff` 为 `native-apps` 生成交给 Codex 的提示词，指定 `to=codex`。”把它的回复和你的要求一起发给 Codex。也可以在终端操作。

```sh
topicboard handoff native-apps --to codex
topicboard handoff native-apps --to codex --json
topicboard export native-apps -o native-apps.md
```

提示词包含主题编号、接手端、生成时的版本和最多五项分工标识。JSON 中会列出全部分工标识。目标客户端必须是该未结案主题的成员。工具不复制对话和原稿，不会派单、授予权限或改变读取进度。接手端需要先读最新状态。生成提示时的版本仅供参考，补读增量应从接手端自己上次确认的版本开始。

`export` 将同一时刻的状态和完整共享流水合并为一个 Markdown 文件，即使视图尚未刷新也能读到已提交记录。省略 `-o` 则输出到终端。请在数据和视图目录以外选择新文件，所在文件系统需支持硬链接。写完后才会生成目标文件，已有文件不会覆盖。分享前请检查内容。两项功能都排除私有、受限和未揭晓的盲评主题。

## 多模型独立盲测

```bash
# 1. 创建盲测主题
topicboard create db-bakeoff \
  --title "本地存储选型盲测" \
  --goal "各端独立评估 SQLite WAL 与 DuckDB 方案，揭晓后横向对比。" \
  --scope "仅作技术评估，揭晓前各端严禁互看。" \
  --mode blind \
  --template research \
  --owner claude \
  --members claude,codex,antigravity

# 2. 先由负责人通过 topic_checkpoint 发公共题面（kind="brief", subject="brief"）。
#    题面发出前，其他端写入会被拒并返回 BRIEF_REQUIRED。
#    发出后各端独立提交方案（自动写入各自隔离分支，Markdown 视图不暴露未揭晓内容）。

# 3. 确认各端分支版本号
topicboard show db-bakeoff

# 4. 人类在终端执行原子揭晓（先校验条件与版本，自动生成校验通过的只读备份，再统一揭晓）
topicboard reveal db-bakeoff --approval-ref "human-review-ok" --confirm-current
# 或使用严格版本 CAS 揭晓：
topicboard reveal db-bakeoff --approval-ref "human-review-ok" --versions '{"antigravity":3,"claude":3,"codex":3}'
```

---

## 需要明确分工时，可以这样做

由人在终端创建主题。

```sh
topicboard create release-review --mode relay --title "版本复核" \
  --goal "核对构建结果，列出遗留问题" --scope "只做本地测试，禁止发布" \
  --owner codex --members codex,antigravity,workbuddy
```

依次把下面的要求交给各端。长期使用可参考[五种客户端的协作规则](https://github.com/harry-water/topicboard-mcp/tree/main/rules)。

1. **Codex**　读取 `release-review`，执行约定的本地测试，写一条包含结果、依据和下一步的检查点。登记 `test-review` 由 Antigravity 负责。
2. **Antigravity**　核对目标和当前分工，复查 `test-review` 的证据，交回简短结论。核对同一件事沿用相同的事项名。
3. **WorkBuddy**　读取状态，向我汇总结果。再次接续时先从上次确认的版本补读增量，再核对当前状态。
4. **Codex**　经我确认后处理分歧、解除分工并结案，回读最终版本和 `REVIEW.md`。

分工只记录责任。它不会自动启动其他工具、授予操作权限或锁定源文件。下一端由你启动，记录里请勿粘贴密钥和私人日志。

如果 `kind` 填错，`BAD_VALUE` 会列出合法值并给出纠正建议。有证据的复核可以用 `verified`。提交复核不会自动解除分工。若结案返回 `ACTIVE_ASSIGNMENTS`，负责人应先核对未解除的事项，对已经验收的事项用原 `subject` 调用 `topic_assign`，指定 `assignee="release"`。每次写入和结案前都要重新核对版本。

## 接力时要留意的规则

- **并发与重试**　写入会在事务内核对 `base_version`。遇到 `VERSION_CONFLICT`，先补读并判断是否仍要提交，调整内容后使用新请求号。上次结果不明时，沿用相同请求号和原参数重试。
- **接续**　每个会话使用独立、稳定的匿名编号。断线后从最后确认的 `since_version` 开始，按 `next_since_version` 翻到 `has_more=false`。服务器生成响应即推进游标，不保证客户端已收到。差量不含状态，普通读取会列出全部有效分工，其他摘要可能折叠在 `state.omitted`。
- **冲突**　各端可更新自己的实测结论。系统会保留其他来源的最新结论，继续核对负责人登记的决定和裁决。出现分歧时暂停结案，待负责人登记裁决。新一轮实验使用新事项名。默认逐字比较摘要，对 `p99 is 18ms` 与 `p99 = 18 ms` 等简单时长表述做有限归一化。系统无法自动理解任意自然语言或验证证据真假。
- **回执**　建题或揭晓返回 `committed: true` 且 `projection: pending` 说明已经提交。若执行的是揭晓，成员此时已能看到答案。请用 `topicboard show` 核对，修复视图访问后在同一工作台执行 `topicboard render`，不要重复操作。
- **可见范围**　`shared` 和 `public` 在 MCP 内限成员访问。即使只有部分成员参加，生成的 Markdown 也在公共视图目录，具备目录读取权限的程序都能看到。`restricted` 和 `private` 为冻结主题，仅本机 CLI 可见。揭晓前盲测答案不写入共享视图。

## 进程内嵌入

自带的服务端每个客户端起一个进程。若一个常驻进程同时服务多个 agent（共享 MCP 宿主、调度器、测试运行器），每次调用新建一个 `Store`，并把当前身份传给 `Store.call`：

```python
from topicboard.storage import Store

def call(data, views, client, tool, **args):
    store = Store(data, views, lang="zh", tz="local")
    try:
        return store.call(client, tool, args)
    finally:
        store.close()
```

每次调用新建 `Store` 开销很小，各自持有一条 SQLite 连接，在工作线程里调用也安全。此时身份不取自启动参数，而由每次调用显式声明。可运行版本见 [examples/embed.py](examples/embed.py)。

## 信任边界

适用于同一系统账号下彼此信任的客户端。名称由启动参数声明，能访问本机文件的程序可能直接读取数据库、备份、视图，也可以使用其他端的名称。请把敏感材料留在原处，由人通过本机 CLI 决定建题和揭晓。

## 运行自测

```bash
python3 -m unittest discover -s tests -v
```

---

## 开源协议

[MIT](https://github.com/harry-water/topicboard-mcp/blob/main/LICENSE)
