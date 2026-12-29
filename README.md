<!-- mcp-name: io.github.harry-water/topicboard-mcp -->
# TopicBoard

**Keep your AI tools. Let them work together.**

Connect each app to TopicBoard once. Keep working in the chat windows you already use. Save a failing test in Codex, then ask Claude Code or Antigravity to read the same topic and pick up the investigation.

[Connect your apps](#connect-your-apps) · [Try it in two chats](#start-with-two-apps) · [Run without AI apps](#try-a-handoff-without-configuring-any-ai-apps) · [简体中文](https://github.com/harry-water/topicboard-mcp/blob/main/README.zh-CN.md)

[![Antigravity drafts an English FAQ, Codex translates it into Chinese, and WorkBuddy checks both versions in their own desktop windows.](https://raw.githubusercontent.com/harry-water/topicboard-mcp/main/docs/media/topicboard-native-apps.gif)](https://github.com/harry-water/topicboard-mcp/releases/download/v0.1.2/topicboard-native-apps.mp4)

**[Watch three native apps in 33 seconds ↗](https://github.com/harry-water/topicboard-mcp/releases/download/v0.1.2/topicboard-native-apps.mp4)** · Antigravity drafts an FAQ → Codex translates it → WorkBuddy checks both versions. [Try it yourself](#try-the-handoff-from-the-video)

TopicBoard is a local MCP server for apps on one computer. They share only what you ask them to save to a topic. Chats stay separate. You choose when to switch and who takes over.

[![CI](https://github.com/harry-water/topicboard-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/harry-water/topicboard-mcp/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/topicboard-mcp)](https://pypi.org/project/topicboard-mcp/)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](https://github.com/harry-water/topicboard-mcp/blob/main/LICENSE)
[![TopicBoard on Glama](https://glama.ai/mcp/servers/harry-water/topicboard-mcp/badges/score.svg)](https://glama.ai/mcp/servers/harry-water/topicboard-mcp)

<details>
<summary>How we recorded the native apps · TopicBoard 0.1.2</summary>

We started each turn on one Mac. Antigravity saved the English draft at v2, Codex added a Chinese translation at v3, and WorkBuddy checked all five points at v4. These are versions of one topic, `native-apps`.

The footage shows three separate native windows. We ran the Codex turn through the official `app-server`, then opened the completed conversation in the Codex desktop app. We cropped the recordings, placed the windows side by side for the opening and closing shots, and trimmed the waits.

</details>

## Start with two apps

[Connect your apps](#connect-your-apps) with `--with-example` to create the sample topic. Now use two fresh chats in the apps you already have. Give the second app only the second prompt.

**Chat A · for example, Codex**

> Suggest a test name for a store that promises free shipping on orders of $50 or more but charges a fee right at the threshold. Read `welcome-topic` in TopicBoard and save the test name and the sample failure in one progress update. Tell me the name and saved version. Leave files unchanged.

**Chat B · for example, Claude Code or Antigravity**

> Read `welcome-topic` in TopicBoard. Give me the exact test name, failure and version from the latest test note. Which condition would you check first? Read only.

**Check the handoff.** B should report the same test name, amount and record version without seeing A’s chat. Try giving the test a different name in A. If B cannot find the note, [check the board and membership](#check-your-setup).

[Use your own test](#hand-off-a-real-test) · [Try the three-app example](#try-the-handoff-from-the-video) · [Set up blind review](#independent-blind-review)

## Catch stale updates and compare independent reviews

| Can a stale save erase a new result? | Can two reviewers work independently? |
| :--- | :--- |
| [![A stale save overwrites an unguarded file. TopicBoard rejects the same stale update.](https://raw.githubusercontent.com/harry-water/topicboard-mcp/main/docs/media/topicboard-handoff.gif)](https://github.com/harry-water/topicboard-mcp/releases/download/v0.1.3/topicboard-handoff.mp4) | [![Two reviewers submit separately. Reveal both findings together.](https://raw.githubusercontent.com/harry-water/topicboard-mcp/main/docs/media/topicboard-blind.gif)](https://github.com/harry-water/topicboard-mcp/releases/download/v0.1.3/topicboard-blind.mp4) |
| [Markdown vs. TopicBoard · 35s](https://github.com/harry-water/topicboard-mcp/releases/download/v0.1.3/topicboard-handoff.mp4) | [Blind review · 35s](https://github.com/harry-water/topicboard-mcp/releases/download/v0.1.3/topicboard-blind.mp4) |

**Handoff.** Both windows read v2. A posts a failed test at v3. When B submits its old draft, TopicBoard rejects the stale update. B can read just the change it missed. The comparison uses a plain `HANDOFF.md` overwrite without editor checks or Git merges.

**Blind review.** One reviewer checks the shipping threshold. The other checks coupons. Neither can see the other’s answer through MCP until you reveal both in the terminal. A process with direct database access can still read the records.

Both clips replay real MCP and CLI results from 0.1.3. [The script](https://github.com/harry-water/topicboard-mcp/blob/main/docs/demos/replay.py) supplies the client requests, sample reviews and reveal step.

## Try a handoff without configuring any AI apps

Start in a fresh directory. The demo uses a temporary board. No model or API key required.

```sh
git clone https://github.com/harry-water/topicboard-mcp.git
cd topicboard-mcp
python3 docs/demos/replay.py
```

Look for `VERSION_CONFLICT` on the stale write. Then watch the lead go from seeing zero private reviews to seeing both after the CLI reveal.

<details>
<summary>Also try a three-client relay with retries and closure</summary>

Run `python3 examples/relay.py` in the same checkout. The [relay demo](https://github.com/harry-water/topicboard-mcp/blob/main/examples/relay.py) starts three local MCP processes against a temporary database. It simulates the clients and checks each result, including a concurrent write and a retry.

```text
v2  Codex records the reviewer. Antigravity reads its assignment.
v4  WorkBuddy receives one update. Retrying v3 leaves the board at v4.
v5  Two writers submit against v4. One wins, the other gets VERSION_CONFLICT.
v7  Codex releases the assignment and closes. WorkBuddy confirms closure.
```

For conflict resolution and blind review, run `python3 examples/demo.py` in the same checkout.

</details>

If TopicBoard helped you pick up a real task, a star helps others find it. [Got stuck?](https://github.com/harry-water/topicboard-mcp/issues) Tell us which two apps you tried and where the handoff stopped. Please leave out private chats and tokens.

## Connect your apps

TopicBoard runs on macOS and Linux with Python 3.9+ and the standard library. The [native Windows release candidate](docs/windows.md) targets Python 3.12 and a local NTFS volume. Each app starts its own stdio MCP process. There’s no extra account, background daemon or network port to manage. You can also read progress in the generated Markdown files.

The Windows candidate supports native read/write handoffs in **Doubao Work** (豆包工作) and **QwenWork** (千问办公), plus a tested single-topic, read-only MCP connection in **WorkBuddy**. Run `topicboard clients` for version and format details. [Windows setup and scope](docs/windows.md).

### Install once

Use `uv tool install topicboard-mcp` or `pipx install topicboard-mcp`. Ensure the tool directory is on your shell PATH. For an existing board, back it up first and upgrade with `uv tool upgrade topicboard-mcp` or `pipx upgrade topicboard-mcp`. Reconnect clients at a safe stopping point. The 0.1.1 and 0.1.2 database format is unchanged.

<details>
<summary>Use pip in a virtual environment</summary>

If you use pip, install in a virtual environment.

```sh
python3 -m venv ~/.venvs/topicboard
. ~/.venvs/topicboard/bin/activate
python -m pip install topicboard-mcp
```

Keep that environment in place. Reactivate it in a new terminal before using the CLI. For upgrades, back up first and run `python -m pip install --upgrade topicboard-mcp` in the same environment.

</details>

### Initialize one board and generate a config for each tool

For Codex and Claude Code, use two distinct lowercase names. The first client owns the example topic.

```sh
topicboard init --clients codex,claude --with-example
topicboard snippet --client codex --format toml
topicboard snippet --client claude --format claude
```

<details>
<summary>Using Antigravity or WorkBuddy too?</summary>

For all of the examples below, use these commands instead on a fresh board. Initializing an existing board again preserves the membership of existing topics.

```sh
topicboard init --clients codex,claude,antigravity,workbuddy --with-example
topicboard snippet --client codex --format toml
topicboard snippet --client claude --format claude
topicboard snippet --client antigravity --format json
topicboard snippet --client workbuddy --format json --no-render
```

</details>

Paste each snippet into the corresponding MCP settings. The client name `claude` refers to Claude Code. For Cursor, use `--format json`. Snippets include the resolved data and view directories so GUI apps can find the same board. When using a custom board, use the same environment or explicit directory flags while generating snippets. For separate boards, choose separate views directories.

Ask each client to call `topic_list`. If both see `welcome-topic`, [try the two prompts](#start-with-two-apps). If one cannot see it, check the name and paths. Running init again preserves existing membership. For a new set of clients, create a separate topic and substitute its ID in both prompts.

<details>
<summary>Custom paths and read-only views</summary>

- The database, configuration and backups live under `~/.local/share/topicboard` by default. Set `TOPICBOARD_DATA_DIR` or `--data-dir` to override. Markdown views default to `~/TopicBoard`. Set `TOPICBOARD_VIEWS_DIR` or `--views-dir` to override. Use `--lang zh` for Chinese views.
- A sandboxed client can use `--no-render` if it can write to SQLite but cannot update the views. Another render-capable client can refresh them.

</details>

### Check your setup

<details>
<summary>Troubleshoot paths and client settings</summary>

`topicboard doctor` checks database integrity, lists default clients and reports missing or pending Markdown views. Add `--topic welcome-topic` to see the actual members. These checks run locally and do not start apps.

- Opt in to checking known settings files with `topicboard doctor --local --topic welcome-topic` for configured Codex, Antigravity and WorkBuddy clients.
- Or specify files with `topicboard doctor --config "codex=$HOME/.codex/config.toml" --topic welcome-topic`. Supply one `--config CLIENT=FILE` per client. Explicit paths override defaults.
- The checker compares the named `topicboard` entry from `snippet`, including the client name, executable and absolute data and view paths. JSON works on all supported versions. TOML inspection needs Python 3.11+. Custom wrappers and renamed entries need manual verification. Exit code 2 indicates a failed or unsupported check, including TOML on Python 3.9–3.10 (`status: unsupported`). Unsafe view permissions and symlinked view directories fail the check. Missing or pending views produce warnings.
- `live_connection: not_tested` means you still need to verify the server in the app with `topic_list` and `topic_read`.

</details>

### Alternative using uvx only

<details>
<summary>Show uvx, source and registry setup</summary>

Choose this route instead of the installed commands above. Initialize first, then generate a durable launcher for each tool. The last command shows what the MCP host runs over stdio.

```sh
uvx --from topicboard-mcp topicboard init --clients codex,claude,antigravity,workbuddy --with-example
uvx --from topicboard-mcp topicboard snippet --client codex --format toml --uvx
uvx topicboard-mcp --client codex
```

For a source checkout, substitute `PYTHONPATH="$PWD/src" python3 -m topicboard` for `topicboard` in the installed examples. Registry clients must supply `--client`. Before initialization the server can list tools. Calls return `NOT_INITIALIZED` until the board exists. Check your directory before creating a new one.

</details>

## When is a shared file enough?

| What you need | A good fit |
| --- | --- |
| Leave a note for the next app | A Markdown file works well when one writer edits it at a time. |
| Update a task from two apps at once | TopicBoard checks the topic version so the second writer can read any changes before retrying. |
| Get two independent reviews | In blind mode, each app’s review stays hidden from the other over MCP until you reveal both from the CLI. |
| Connect a second computer or schedule a handoff | Use an existing trusted SSH channel to reach one local board. A client can run its own timed task. [Windows setup](docs/windows.md) |
| Wait for a specific Windows relay checkpoint | `topicboard wait` verifies the version, clients, kind, subject and request ID. `topicboard wake` adds a durable claim for a local signal, taskbar alert or WorkBuddy draft request. Application submission and completion require separate checks. [Windows guide](docs/windows.md) |

## Hand off a real test

Open the same checkout in Codex and Claude Code. Once both can read `welcome-topic`, create a separate topic in your terminal.

```sh
topicboard create first-fix --mode relay --title "Check one failing test" \
  --goal "Reproduce a failure and verify the next step" \
  --scope "Local tests only. No edits or commits." --owner codex --members codex,claude
```

1. **Codex** — Give it a trusted test command. Ask it to reproduce the failure, save the command, the result and anything it ruled out to `first-fix`, then use `topic_handoff` with `to=claude`.
2. **Claude Code** — Paste the generated prompt. Ask it to read the latest topic, explain which hypothesis is still open and record the result of one test you approve. Leave the files unchanged.

A handoff prompt points to the topic. The receiving app still needs to read it. TopicBoard checks writes to its own records and does not lock your source files.

## Try a coding handoff

Connect Codex, Claude Code and Antigravity to the same board. Open the same project checkout in each app. Create a topic once in your terminal:

```sh
topicboard create test-fix --mode relay --template project \
  --title "Fix a failing test" --goal "Reproduce, fix and review one failure" \
  --scope "One local checkout. Record commands and results. No commits or pushes." \
  --owner codex --members codex,claude,antigravity
```

Give Codex a failing test command you trust, then try these prompts one at a time:

| App | What to ask |
| --- | --- |
| Codex | Run the test. Save the command, failure and anything you ruled out to TopicBoard topic `test-fix`. Leave the code unchanged. |
| Claude Code | Read `test-fix`. Reproduce the failure, make the smallest fix you can and rerun the test. Save the changed paths and result to the topic. |
| Antigravity | Read `test-fix` and inspect the local diff. Check whether the fix covers the original failure. Save your findings without editing the code. |

If you prefer a generated prompt, ask Codex to use `topic_handoff` for `test-fix` with `to=claude`. Paste the prompt into Claude Code with your instructions. [How handoff prompts work](#pass-the-work-on).

## Three apps, one FAQ

[Watch the original handoff](https://github.com/harry-water/topicboard-mcp/releases/download/v0.1.2/topicboard-native-apps.mp4) or follow the steps below.

### Try the handoff from the video

With all three apps connected, create a topic once in your terminal.

```sh
topicboard create native-apps --mode relay --template writing \
  --title "Can I keep using my AI apps?" \
  --goal "Answer the FAQ in English and Chinese." \
  --scope "One computer. Set up MCP once per app. Keep using the original apps. Only saved updates are shared. No automatic chat sync. You start each turn." \
  --owner codex --members antigravity,codex,workbuddy
```

Use each app’s usual chat box. Wait for it to save its work before moving on.

1. **Antigravity** — Read the TopicBoard topic `native-apps`. Write a one-sentence English answer based on its scope and save it to the topic.
2. **Codex** — Read Antigravity’s draft in `native-apps`. Translate it into natural Chinese and save the translation to the same topic. Show me both versions.
3. **WorkBuddy** — Read `native-apps`. Check the English and Chinese answers point by point and save your findings to the topic.

Ask Codex to read back the topic and show who saved each update. If you used `--no-render` for WorkBuddy as above, run `topicboard render` before checking the Markdown log at `~/TopicBoard/native-apps/LOG.md` (default path).

### Pass the work on

After saving the English draft, ask Antigravity to “use `topic_handoff` for `native-apps` with `to=codex` and show me the prompt.” Paste it in Codex with your request. You can also use the terminal.

```sh
topicboard handoff native-apps --to codex
topicboard handoff native-apps --to codex --json
topicboard export native-apps -o native-apps.md
```

The prompt includes the topic ID, target, snapshot version and up to five assignment keys. JSON includes all assigned keys. The target must be a member of the open topic. No conversation or draft is copied. The recipient needs to read the current state and use its own last confirmed version for deltas. The snapshot version is only a reference. No assignment, authorization, automatic dispatch or cursor update occurs.

`export` reads the current state and full shared history in one snapshot, even if the Markdown views are stale. Omit `-o` to print to stdout. Choose a new file outside the managed directories on a filesystem that supports hard links. The final name appears only after the file is written. Review the contents before sharing. Both commands exclude private, restricted and unrevealed blind topics.

## Independent blind review

Want Claude, Codex, and Antigravity to independently analyze a problem or draft an architecture without seeing each other's answers first?

```bash
# 1. Create a blind-mode topic
topicboard create db-bakeoff \
  --title "Storage Engine Evaluation" \
  --goal "Independently evaluate SQLite vs DuckDB for local telemetry." \
  --scope "Analysis and benchmarks only; no cross-reading before reveal." \
  --mode blind \
  --template research \
  --owner claude \
  --members claude,codex,antigravity

# 2. Have the owner post the shared brief (kind="brief", subject="brief") first.
#    Until the brief is posted, member checkpoints return BRIEF_REQUIRED.
#    Once posted, each member submits its independent checkpoint onto an isolated branch.

# 3. Inspect branch versions when all clients finish
topicboard show db-bakeoff

# 4. Reveal atomically (validates versions, takes a verified SQLite backup, then merges all branches)
topicboard reveal db-bakeoff --approval-ref "human-review-ok" --confirm-current
# Or with strict CAS against exact branch versions:
topicboard reveal db-bakeoff --approval-ref "human-review-ok" --versions '{"antigravity":3,"claude":3,"codex":3}'
```

---

## Another example with assignments

Create one topic as the human administrator.

```sh
topicboard create release-review --mode relay --title "Release review" \
  --goal "Check the build and record any remaining issues" \
  --scope "Local tests only. No publishing." \
  --owner codex --members codex,antigravity,workbuddy
```

Give the following instructions to each tool in turn. See the [client rules](https://github.com/harry-water/topicboard-mcp/tree/main/rules) for reusable templates.

1. **Codex** — Read `release-review`, run the agreed local tests and record a checkpoint with the result, evidence and next step. Assign `test-review` to Antigravity.
2. **Antigravity** — Read the goal and active assignments. Check the evidence for `test-review` and post a short finding. Use the same subject for the same claim.
3. **WorkBuddy** — Read the current state and summarize the findings for me. On the next visit, read only the changes since the last confirmed version before checking the state.
4. **Codex** — After my approval, resolve any open issues, release the assignment and close. Verify the final version and `REVIEW.md`.

Assignments record responsibility. They never run another agent, grant permission or lock a source file. The user starts each tool. Keep credentials and private logs out of checkpoints.

### What makes a handoff reliable?

- **Versions.** Writes check `base_version` inside a SQLite transaction. On `VERSION_CONFLICT`, read the missing pages and reconsider the change. Use a new request ID if you submit a revised write. For an uncertain outcome, retry the identical request with its original ID.
- **Resuming.** Give each session a stable anonymous ID. Page from the last confirmed `since_version` using `next_since_version` until `has_more` is false. A response advances the server cursor even if delivery fails. Delta pages omit state. A normal read includes all active assignments and may fold older records under `state.omitted`.
- **Disagreements.** A client can revise its own claim. Other clients' latest claims and the owner's decision or resolution still count. A mismatch on the same subject blocks closure until the owner posts a resolution. Use a new subject for a different run. Comparisons use exact summaries, with narrow exceptions for simple durations such as `p99 is 18ms` and `p99 = 18 ms`. TopicBoard does not interpret arbitrary prose or verify the truth of evidence.
- **Receipts.** If create or reveal returns `committed: true` with `projection: pending`, the change is already live. Revealed answers are visible to members. Check `topicboard show`, fix view access and run `topicboard render` on the same board. Do not repeat the action.
- **Visibility.** MCP limits `shared` and `public` topics to listed members. Both render to a common Markdown directory, even for a subset of clients. Any program with access to that directory can read the files. `restricted` and `private` are frozen, CLI-only topics. Blind answers stay out of shared views until reveal.

## Embed in one process

The bundled server starts one process per client. If a single long-lived
process serves several agents (a shared MCP host, a scheduler, a test runner),
open a `Store` per call and pass the acting client to `Store.call`:

```python
from topicboard.storage import Store

def call(data, views, client, tool, **args):
    store = Store(data, views, lang="en", tz="utc")
    try:
        return store.call(client, tool, args)
    finally:
        store.close()
```

A short-lived `Store` per call is cheap, and each call keeps its own SQLite
connection, so it is safe from worker threads. Client names are not taken from
argv here; every call declares who is acting. See
[examples/embed.py](examples/embed.py) for a runnable version.

## Reference

### MCP Tools (exposed to AI clients)

| Tool | Who | Purpose |
| :--- | :--- | :--- |
| `topic_list` | Any member | List visible active (or closed) topics for this client. |
| `topic_read` | Any member | Read compact state + recent events, or page deltas with `since_version` / `use_cursor`. |
| `topic_handoff` | Member to member | Generate a read-only handoff prompt with `topic_id` and `to`. |
| `topic_checkpoint` | Member (`decision` / `resolution` / `brief` are owner-only) | Record an evidence-backed `progress`, `verified`, `proposal`, `blocker`, `conflict`, `decision`, `resolution`, or blind `brief`. Note: only the topic owner may clear a blocker or conflict via `resolution`. |
| `topic_assign` | Owner only | Record or release (`assignee="release"`) a task assignment. Never auto-dispatches agents. |
| `topic_close` | Owner only | Close a topic once blockers, conflicts, and assignments are cleared; generates `REVIEW.md`. |

A rejected checkpoint with an invalid `kind` returns `BAD_VALUE`, the allowed kinds and a correction hint. A review with evidence can use `verified`. It does not release an assignment. If closing returns `ACTIVE_ASSIGNMENTS`, the owner should check the remaining subjects, release accepted ones with `topic_assign` using `assignee="release"` and re-read the version before each write.

### Human Admin CLI (`topicboard`)

- `topicboard init` — Initialize SQLite DB, `config.json`, and Markdown views directory.
- `topicboard snippet --client <name>` — Print ready-to-paste MCP client config with absolute paths.
- `topicboard create <topic_id> ...` — Create a new topic with explicit goal, scope, mode, owner, and members.
- `topicboard list [--include-closed]` — List topics from the local authority.
- `topicboard show <topic_id>` — Inspect metadata, per-branch versions, and active assignments.
- `topicboard reveal <topic_id>` — Validate, back up, and atomically reveal a `blind` topic.
- `topicboard render` — Force-rebuild all read-only Markdown views from SQLite.
- `topicboard backup` — Create a hot, integrity-checked, read-only (`0400`) SQLite snapshot.
- `topicboard doctor [--topic ID] [--local] [--config CLIENT=FILE]` — Check settings and membership.
- `topicboard handoff ID --to CLIENT [--json]` — Prepare a prompt for another app.
- `topicboard export ID [-o FILE]` — Save a single Markdown snapshot.
- `topicboard status` — Run `PRAGMA quick_check`, foreign key, feed, head, and blind-visibility checks.
- `topicboard contract` — Print the MCP tool JSON schemas.
- `topicboard mcp --client <name>` — Run the stdio MCP server (alias of `topicboard-mcp`).

---

## Trust boundary

TopicBoard is for cooperating tools under a single OS account. Client names are self-declared. A process with local access can read SQLite, backups or shared files and can choose another client name. Keep sensitive material outside the board. Use the CLI for human approval of creation and reveal.

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

---

## License

[MIT](https://github.com/harry-water/topicboard-mcp/blob/main/LICENSE)
