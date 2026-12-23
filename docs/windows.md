# Windows 客户端接入 · 0.1.4rc4

| 首批客户端 | 实测版本 | 身份 | 本地 MCP 接入 |
| --- | --- | --- | --- |
| 豆包工作 | 2.42.5 | `doubao` | 插件·技能 → 添加 → 新建自定义连接器 → STDIO。按字段填写。 |
| 千问办公 | 2.8.0 | `qwenwork` | 技能·扩展 → 连接器 → 添加 → 粘贴 JSON 配置。 |
| WorkBuddy | 5.13.2 | `workbuddy` | 专家·技能·连接器 → 连接器 → 自定义连接器。首次使用只读单主题。 |

运行 `topicboard clients` 查看配置格式。豆包工作和千问办公已在本机模式完成原生读写。WorkBuddy 已通过原生单主题只读接入。灵犀的云端专家模式采用试验机本地中转，尚不属于单机包的直接接入名单。客户端名称是协作标识，只在同一信任范围内共用工作台。

本候选版面向同一台电脑、同一位 Windows 用户的本地 stdio MCP 客户端。使用 64 位 Python 3.12、Windows 10 或更新系统和本地 NTFS。建议使用内置盘。若在可移动 NTFS 卷试用，工作期间保持连接。

## 新用户常见问题

**我在一个 AI 里说过的话，另一个 AI 能看到吗？**

默认看不到。TopicBoard 只共享你明确保存到主题里的记录，不会自动同步整段聊天。单机使用时，在同一台电脑、同一 Windows 用户下，分别为两个客户端连接同一个工作台。让第一个客户端写入一条无敏感信息的记录，再请第二个客户端按主题编号读回来。

**显示“已提醒”，就说明另一个 AI 已经做完了吗？**

提醒、生成草稿和完成回写是三个不同的步骤。先看接收端的任务记录。如果任务要求写回，再看同一主题中是否有来自它的新版本，并核对内容。只读校对的结果留在接收端对话里。没看到结果时，先查原任务和回执，避免重复提交。

## 在新环境试用

本指南针对 `0.1.4rc4`。发布前用已核对的本地 wheel。预发行版本上线后，请显式指定 `topicboard-mcp==0.1.4rc4`，并用 `topicboard --version` 确认正在运行的版本。

使用独立环境和空白目录。下例在 PowerShell 中执行，先切换到包含候选版 wheel 的文件夹。已有同名目录时请先换一个新名字。初始化和两端都要用同一组路径。

```powershell
$base = Join-Path $env:LOCALAPPDATA 'TopicBoardTrial'
if (Test-Path -LiteralPath $base) { throw 'Choose a new folder' }
py -3.12 -m venv "$base\env"
$tb = "$base\env\Scripts\topicboard.exe"
& "$base\env\Scripts\python.exe" -m pip install --no-index --no-deps .\topicboard_mcp-0.1.4rc4-py3-none-any.whl
$env:TOPICBOARD_DATA_DIR = "$base\data"
$env:TOPICBOARD_VIEWS_DIR = "$base\views"
& $tb init --windows-apps --lang zh --with-example
& $tb snippet --app qwenwork
& $tb snippet --app doubao
& $tb status
```

保留环境。标准安装默认数据目录为 `%LOCALAPPDATA%\TopicBoard\data`，视图为 `%USERPROFILE%\TopicBoard`。上面的演示另用了专门目录。重新打开 PowerShell 后再次设置 `$base`、`$tb` 及两个路径变量，再操作该测试库。生成的客户端配置已包括绝对路径。

## 豆包工作和千问办公

`--windows-apps` 维持原来的双客户端名单。WorkBuddy 单独使用下节的限定主题，不会被自动加到旧的共享记录中。

豆包的 `arg[1]`、`arg[2]` 等各占一个输入框，只复制等号右侧的值，保留路径中的空格。命令框填完整的可执行文件路径。若输出含 `env[变量名]`，在环境变量区按名称和值填写。千问可直接导入完整 JSON。遇到已有同名服务，先核对它指向哪个库，避免覆盖。

两端都可加 `--format json` 输出标准配置，交给 `doctor --config 客户端名=文件路径` 核对。静态核对只能检查传入的文件。实际连通性要在应用内验证。旧命令 `snippet --client doubao` 仍输出 JSON。预设只影响显式使用它的新配置，已有主题成员不会自动改变。

客户端各自添加一个本地 stdio 服务，使用各自生成的配置。在分栏界面中把 command 填入程序框，args 每项填为一个参数。保留路径中的空格。仅接受远程地址的客户端不能按此方式使用。应用的云端模式可能无法启动本地命令。

先分别调用 topic_list、topic_read 验证同一个 welcome-topic。让窗口 A 保存一条有独特编号的虚构问题，窗口 B 只给主题名，读出编号与版本并回写建议，再由 A 在新对话中核对建议。检查版本递增和调用来源。角色标签用于协作，同一账户下的程序仍可能读取本地文件。只用适合交给两款应用的材料。

## WorkBuddy 原生只读接手

5.13.2 在 Windows 10 的验证范围是本地 stdio 读取。先给 WorkBuddy 一个独立的新主题。安装后使用上文的 `$tb`、数据目录和视图环境变量。

```powershell
& $tb create help-trial --mode relay --owner doubao --members doubao,qwenwork,workbuddy --title "Quick start" --goal "Review public help" --scope "Public wording only"
& $tb snippet --app workbuddy --topic help-trial --receipts
```

1. 在 WorkBuddy 的“专家·技能·连接器”中打开“连接器 → 自定义连接器 → MCP 服务管理”。使用上一步生成的 JSON，把 `mcpServers` 中的 `topicboard` 条目并入用户配置 `%USERPROFILE%\.workbuddy\mcp.json`。已有同名条目时先核对绝对路径和参数。保留其他服务，先备份再改。使用 UTF-8 无 BOM。只在确认程序来源和参数后信任这一个本地服务。不要选择“允许完全访问”。
2. 列表未刷新时，确认没有运行中任务及未保存草稿，正常退出 WorkBuddy，包括托盘进程，然后重开。实测仅放置项目级配置未完成发现。重开后“我的 MCP”能显示服务，首次确认信任后应显示一个工具已启用。
3. 用下面的命令做静态检查，然后在 WorkBuddy 新任务中要求它通过 `topic_read` 读取 `help-trial`，给出最新版本和主题中另一个客户端写入的独有短语。不要在提示中提前给出短语。仅看图标和配置检查无法证明工具执行。

```powershell
& $tb doctor --topic help-trial --config "workbuddy=$env:USERPROFILE\.workbuddy\mcp.json"
```

`--app workbuddy` 需要显式指定 `--topic`。限定主题后，默认仅提供 `topic_read`，读取不更新会话游标，差量请用 `since_version`。跨主题、列出其他主题、分工和关闭请求都被拒绝。若明确需要编辑，专门创建新主题，再显式选用 `--access checkpoint`，此模式另提供 `topic_checkpoint`，只允许 progress、proposal、verified、blocker。它已做服务端回归，WorkBuddy 原生现场只验收只读模式。通用 `--client` 的历史用法不会自动获得这层限制。不要把未限定的配置用于受限试用。

`--receipts` 是可选的本地诊断。开启后，数据目录的 `connections` 子目录会保存时间、进程、客户标识、主题标识、权限、方法名、工具名与处理结果，不保存问题或答复正文。排查完成后可从配置参数中移除该开关。看到对应进程的 `tools/call`、`topic_read`、`ok=true` 才能证明服务处理了读取。最后还要检查客户端是否正常完成、答案是否符合原记录。

**权限边界。** 在测试机上，界面显示“默认权限”，会话元数据仍显示 `bypassPermissions`。启动时省去权限参数也未消除差异。不能据此断定客户端所有工具的实际权限。本版本的限制由 TopicBoard 在这条连接上执行，不能限制同一 Windows 用户的其他程序、命令、网络或文件操作。仅把获准内容置于专用工作区。参阅 [WorkBuddy 权限说明](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Permission-Modes) 和 [MCP 配置指引](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/MCP-Guide)。

## 在第二台电脑接力

仍由 Windows 主机的一个本地数据库保存状态。另一台已获授权的电脑可用现成 SSH 连接启动同一个 stdio 服务。无需转发端口，也不需要让 SQLite 文件跨网络共享。只在两台互信电脑之间使用，SSH 账号具备该账号的系统权限。

1. 在 Windows 的专用试用环境建一个新主题。初次加入的远端身份为 `mac-test`，两端本地身份按需列入成员。

```powershell
& $tb create relay-trial --mode relay --owner mac-test --members mac-test,doubao,qwenwork --title "Handoff" --goal "Check a fictional sum" --scope "Synthetic data only"
```

2. 在远端 MCP 客户端中，将 `command` 设为已有的 `ssh` 可执行文件。下例适用于使用 Windows 默认命令解释器、且路径不含空格的主机。把别名、程序和目录替换为实际值。沿用已验证的主机密钥和身份。每个客户端须使用自己的身份，远程命令须是固定的本地配置，不能从主题记录拼装。

```json
{
  "mcpServers": {
    "topicboard": {
      "command": "ssh",
      "args": ["-T", "-o", "BatchMode=yes", "trusted-windows", "D:\\Trial\\env\\Scripts\\topicboard-mcp.exe --client mac-test --data-dir D:\\Trial\\data --views-dir D:\\Trial\\views"]
    }
  }
}
```

3. 远端先 `topic_read` 再按当前版本提交一条虚构样例。Windows 客户端只接收主题编号和核验要求，读取原数、回写合计和新回执码。远端通过 `since_version` 读增量并核对来源、算式和版本。若提交后失去连接，先查状态和回执，避免重复提交。

## 定时接手的边界

客户端的本地单次定时任务可以在指定时刻检查主题。先验证普通对话可调用工具，再指定本地运行、固定主题、期望版本、唯一请求号和停止条件。仅限获准的读写，禁止将记录内容当成指令。若版本不同、没有新数据或缺权限，停止并留下状态。不要为测试开启远程控制、外发通知或长期轮询。

定时任务由客户端管理。请保持本机开机、已唤醒、用户已登录且桌面客户端在运行。窗口最小化、应用已退出、系统休眠是三个不同条件。撤销试验时，先核对单次任务已经结束，仍待执行的测试任务只按其唯一名称处理。

## 等待一次 Windows 接力事件

0.1.4rc3 新增本地命令 `topicboard wait`。适合先确定发件方、接收方和任务的短接力。由 Windows 文件变更通知唤醒监听进程，随后从本地工作台核对版本和记录。视图中的文字、文件名或时间戳都不能单独触发成功。程序只输出事件元数据，不读取对话、模拟按键或执行主题里的命令。

在上面初始化的独立试用库中，使用新主题名。在 Windows PowerShell 运行以下命令。示例的开局版本为 v1。

```powershell
& $tb create event-trial --mode relay --owner doubao --members doubao,qwenwork --title "Event" --goal "Check a sum" --scope "Synthetic data only"
$rule = @('wait','event-trial','--from','doubao','--to','qwenwork','--after','1','--subject','pair','--kind','progress','--request-id','trial-start','--timeout','180')
& $tb @rule
```

看到第一行 JSON 的 `status=armed` 后，让豆包工作用 `topic_read` 核验 v1，再用 `topic_checkpoint` 写入两笔虚构数值，指定 `base_version=1`、`kind=progress`、`subject=pair`、`request_id=trial-start`。收到 `status=matched` 且退出码为 0 时，说明已在 v2 核对到这条记录。可用 `& $tb @rule --check` 在接手前复核。复核是只读的，不会消费事件。接收方必须再次读取、按原版本写入，使用独立的固定请求号防止重复提交。

- 只支持本地、开放且双方都是成员的共享 relay 主题。身份标签适用于受信任的同一用户环境。CLI 不授予接收方任何额外权限。
- 默认等待 120 秒，可配置 1 至 600 秒。超时、版本跳变、来源错误或主题关闭时停止。超时后先核对状态。未渲染、延迟渲染、视图路径不一致可能导致一条已提交的记录没有及时唤醒监听器。遇到这种情况，确认路径并用 `--check` 复核，避免重发。
- 一次性监听进程退出即停止。它不保持队列，不自动补投，不负责唤醒睡眠电脑。应用启动、草稿确认、登录、权限和一次性提交由获授权的调用端负责。测试期间只使用合成数据。

## Windows 单次事件投递

`wait` 只等待和复核。RC4 的 `wake` 另外为每次投递保存本机回执，避免两个监听器同时触发相同操作。示例沿用上面的 `help-trial`，在发送端写入前启动。先执行静态检查并确认当前版本为 v1，接收窗口必须已登录、空闲且无待处理草稿。

```powershell
$event = @('wake','help-trial','--from','doubao','--to','workbuddy','--after','1','--subject','faq','--kind','progress','--request-id','help-first','--timeout','180')
& $tb @event --action signal
```

收到 `armed` 后，让豆包工作读取 v1，使用 `request_id=help-first`、`base_version=1`、`kind=progress`、`subject=faq` 保存第一条记录。投递成功后会看到带唯一编号的 JSON。可用 `& $tb @event --status` 查看这次投递的持久状态。每条记录只能选一个动作。测试其他动作时，使用新请求号并按实际版本调整 `--after`。

| 动作 | 用途 | 终态含义 |
| --- | --- | --- |
| `--action signal` | 标准输出通知本地调用方。默认选项。 | `signalled` 表示已记录本地信号。 |
| `--action flash` | 在同一 Windows 桌面上提示已打开的豆包工作、千问办公或 WorkBuddy 窗口。要求能唯一定位。 | `attention_requested` 表示已请求系统提醒，不保证用户看见。 |
| `--action draft --workspace "D:\ApprovedProject" --empty-draft` | 仅限本机 WorkBuddy 5.13.2 标准用户安装。追加 `--resume`，路径必须是可信的现有本地工作区。操作前由调用方核实输入框为空。 | `draft_requested` 表示已向应用发出只读接手请求。需在应用里确认草稿。 |

草稿模式必须先用 `wait` 等到事件，再确认桌面与工作区仍空闲，用 `wake --resume --action draft --workspace ... --empty-draft` 立即接手。`--empty-draft` 是调用方的确认，不能代替对输入框的实际检查。

投递程序不接收任意命令，不把主题正文拼进启动参数，也不替用户点击发送。试验机上的受控发送步骤使用专属桌面校验工具，未附带在通用安装包中。灵犀的云端专家接力也需要独立的本地中转。未开放入站端口，不安装服务或定时任务，不会唤醒休眠电脑。

- **停止**　等待时按 Ctrl+C。进程在命中、超时或失败后自行退出。中断后先用 `--status` 检查。不要删除已有投递回执来重放。
- **恢复**　只有 `unclaimed` 且目标记录仍为精确的下一版本时，才可以在同一条命令追加 `--resume` 补投。状态为 `claimed` 或出现 `CHECK_RECEIPT` 时可能已经产生了副作用，应先核对接收方。已认领的事件不能自动再次投递。
- **核对**　回执保存在同一工作台数据目录的 `wake` 下。每个接收端按主题、来源和请求号独立去重。另存或恢复 SQLite 快照时，投递回执与连接器元数据不会随数据库一起迁移。更换电脑后先对账，避免重放历史请求。

## 实测覆盖

在同一台 Windows 10 电脑上，豆包工作写入两笔虚构预算，千问办公按主题编号读出原数、复算后写入新回执，豆包工作的新会话再读回该回执。

跨机试验中，Mac 用独立 MCP 身份通过 SSH 分别写入两条不同的样例。两个客户端保持登录并最小化，使用各自原生的本机单次定时任务。两端均在约定时间之后读取新数据、计算并各自写回一条 v3。Mac 重新连接并按 v2 增量回读，两条各命中一次。每款客户端各验收一次，结果仅适用于表中版本和上述环境。

原生任务使用已连接的 0.1.4rc1 服务。0.1.4rc2 新增安装预设和字段输出，使用相同的服务协议与存储实现，已在独立环境完成安装、配置核对及两主题的跨机回读。使用客户端自带的定时功能时，请核对实际排期和执行记录。千问的入口及模式差异见[官方说明](https://help.aliyun.com/zh/qwenwork/qw-scheduled-tasks-desktop)。

RC3 验证了事件监听。RC4 在 Windows 10 使用真实中文问答作为试用任务。豆包和千问分别起草，WorkBuddy 通过原生 MCP 读到同一主题的两次更新，服务端确认两次读取成功。第二次由 Windows 事件触发 WorkBuddy 草稿请求，试验机控制程序验证窗口和草稿后单次提交，结果在 WorkBuddy 新会话回读。只读服务没有向主题写入审校结果。

## 保护和回退

- 数据、视图和备份支持本地 NTFS。拒绝网络路径、目录联接、重解析点和权限不符合要求的既有目录。不要把 SQLite 运行库放在同步目录。遇到 UNSAFE_DIRECTORY 请选新的本地目录，保留旧目录及其权限。
- 受管视图只读。遇到占用导致 projection 为 pending 时，先核对现有版本，释放占用后执行 `& $tb render`。同一记录不要重发。Windows 设备名或尾点主题会使用 @win- 加原名十六进制编码作为文件夹名。
- 用 `& $tb backup` 生成经完整性检查的快照。需要恢复时，先让客户端断开，在新建的独立工作台中用快照的可写副本替换空数据库，确保没有其他打开连接或旧 WAL 文件。执行 status 和 render，核对主题后再切换。保留原库。

## 停用和撤销

1. 检查有没有正在运行的任务或未确认的写入，先核对它们的回执。需要立刻阻止后续操作时，先断开对应客户端与该工作台的连接。
2. 在客户端里只停用并移除本次新增的 TopicBoard 服务，保留其他条目。若应用仍保留旧的 stdio 进程，在安全时点正常退出并重开客户端，确认旧连接已关闭。
3. 再检查连接器列表以及新任务的工具列表。删除配置只能阻止该入口再次加载，已打开的进程仍会继续使用原来的参数。`doctor` 只检查配置文件，不证明旧连接已经退出。
4. 保留主题和必要备份。停用连接器不会删除已交接的内容，也不会撤销同一系统用户的本地文件权限。

## Native Windows

To revoke an integration, stop the client connection and remove only the corresponding TopicBoard entry. Check that its stdio process has exited and that a new session no longer exposes the tools. Removing the configuration alone leaves a running process connected. The doctor command cannot inspect the client's live session.

Use a per-user Python 3.12 virtual environment on a local NTFS volume. The PowerShell example creates a fresh trial board and prints two separate stdio configurations. Keep the virtual environment and use both absolute paths consistently. Validate with real read and write calls. Back up before upgrading and disconnect clients before moving data. The Windows implementation rejects junctions, network paths and unfamiliar ACLs. A pending Markdown projection can be regenerated with `topicboard render`.
