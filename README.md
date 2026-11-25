# handoff-mcp

An MCP server and matching CLI (`handoff`) that lets your AI assistant send a
prompt to another local AI CLI (OpenAI **Codex** or Google **Antigravity**) and
return the answer inline.

Why you might use it:

- **Independent second opinion:** ask a different provider to review a draft,
  argument, plan, or code diff.
- **Separate account limits:** Codex uses your OpenAI / ChatGPT CLI account, and
  Antigravity uses your Google account, separate from your main assistant.
- **PDF and image review:** Antigravity accepts PDFs, screenshots, and diagrams;
  Codex accepts text files and images.
- **Background jobs:** start a longer review asynchronously and wait for it to
  finish without blocking.

---

## Backends and capabilities

Guidance reviewed as of **2026-11-24** (see [Maintenance](#maintenance)).

| | **codex** (`codex exec`) | **antigravity** (`agy`) |
|---|---|---|
| Account | Separate OpenAI / ChatGPT CLI sign-in (`codex login`) | Separate Google CLI sign-in (`agy`) |
| Attachments | Plain text files and images (not PDFs) | Plain text files, images, and PDFs |
| Default read-only mode | **read-only (sandboxed)** (Codex enforces a read-only sandbox) | **advisory read-only, not sandboxed** (plan mode is guidance only, not a hard write block) |
| Good fit for | Reviewing text, drafts, arguments, and code; read-only folder inspection | Reviewing PDFs, screenshots, diagrams, and very large files |

Having a paid web subscription (such as ChatGPT Plus or Google AI Pro) does not
install or sign in the local CLI automatically. You only need to install and
sign in to the provider(s) you plan to use.

---

## Privacy, routing, and read-only boundaries

- **No silent cross-provider fallback:** by default, `handoff` sends your prompt
  and attachments **only** to the provider you named. If that provider fails due
  to a quota limit or expired sign-in, `handoff` stops with a clear message and
  never sends your material to another provider behind your back.
- **Opt-in fallback and allowlist:** if your data policy allows sending the
  material to more than one provider, you can opt in with `--rotate` (or
  `HANDOFF_ROTATE=1`) and restrict which providers may receive requests with
  `--allow-provider` (or `HANDOFF_ALLOWED_PROVIDERS=codex,antigravity`).
- **Provider and mode in every result:** every result starts with a header
  showing the exact provider actually used and its execution mode, for example:
  `[handoff: provider=codex, mode=read-only (sandboxed)]` or
  `[handoff: provider=antigravity, mode=advisory read-only, not sandboxed]`.
- **Antigravity read-only limit:** `agy` cannot prompt for tool permissions
  non-interactively, so `handoff` passes `--dangerously-skip-permissions` with
  `--mode plan`. Testing showed that `--mode plan` does not block file writes.
  Keep Antigravity inputs to approved material and avoid passing sensitive
  folders via `-C`/`cwd` unless you accept that writes are not hard-blocked.

---

## Fresh-user setup (macOS)

### Prerequisites

You need:
- macOS Terminal
- `uv` (Python tool installer): `brew install uv` or see https://docs.astral.sh/uv/getting-started/installation/
- Homebrew (`https://brew.sh`) or Node.js (`npm`) to install the provider CLI(s) you want

### 1. Install only the provider CLI(s) you want to use

**Codex (OpenAI):**
```bash
brew install codex        # or: npm install -g @openai/codex
codex login               # sign in with your ChatGPT or OpenAI account
codex login status        # check that it says you are logged in
```
Docs: https://developers.openai.com/codex/cli

**Antigravity (Google):**
```bash
brew install --cask antigravity-cli
agy                       # run once, sign in with your Google account, then quit (Ctrl+D twice)
```
Docs: https://antigravity.google/docs/getting-started

### 2. Install `handoff` and `handoff-mcp`

From a local checkout or downloaded copy of this repository:
```bash
uv tool install --force .
```
(Or replace `.` with the path or Git URL of your `handoff-mcp` folder.)

This installs both the `handoff` CLI and the `handoff-mcp` MCP server onto your
`PATH`.

### 3. Check setup and run a harmless test

Check which providers are installed and signed in (missing or expired tools
print exact setup actions):
```bash
handoff --status
```

Before enabling any automatic routing, run a harmless public-text check on each
provider you configured:
```bash
handoff codex "Reply with OK"
handoff antigravity "Reply with OK"
```

### 4. (Optional) Register the MCP server with Claude Code

```bash
claude mcp add handoff -- handoff-mcp
```

---

## CLI usage

```bash
# Review a text or code file with Codex (sandboxed read-only by default)
handoff codex "Review this draft for unclear claims" -f draft.md

# Visual or PDF review with Antigravity (advisory read-only, not sandboxed)
handoff antigravity "Summarize the key obligations in this PDF" -f document.pdf
handoff antigravity "What is unclear in this chart?" -f chart.png

# Let Codex inspect a project folder (read-only sandbox)
handoff codex "Check for broken links in this folder" -C ~/Documents/my-project

# Opt in to letting the peer edit files
handoff codex "Fix the typos in this file" -f notes.md --approve

# Opt in to cross-provider fallback within an explicit allowlist
handoff codex "Review this public summary" --rotate --allow-provider codex,antigravity

# Long job, streaming progress until done
handoff codex "Review all files for consistency" -C ~/Documents/my-project --async

# Status and capability guide
handoff --status
handoff --guidance
```

---

## MCP tools

| Tool | Purpose |
|------|---------|
| `handoff` | Run a backend synchronously and return its answer (with provider and mode header). |
| `handoff_start` | Start a background job and return a job id immediately. |
| `handoff_wait` | Block until a job finishes, then return its result. |
| `handoff_status` | Peek at a job: `state`, `provider_used`, `mode`, `elapsed_s`, `log_tail`, `result`. |
| `handoff_map` | Fan out multiple independent tasks in parallel under one group handle. |
| `handoff_group_wait` | Block until every job in a group finishes. |
| `handoff_group_status` | Peek at the aggregate state of a group. |
| `handoff_jobs` | List recent jobs. |
| `handoff_backends` | Install and sign-in readiness with concrete next actions. |
| `handoff_guidance` | Capability-based provider routing guide. |

### `handoff(prompt, backend, files=[], model="", cwd=None, approve=False, timeout=600, rotate=None, allowed_backends=None)`

- `prompt`: self-contained instruction. The peer has none of your conversation's
  context.
- `backend`: `"codex"` or `"antigravity"`.
- `files`: absolute or `~` paths. Codex accepts text and images; Antigravity
  accepts text, images, and PDFs. Attachments are copied into a temporary
  workspace before sending.
- `model`: optional model id override; empty uses the CLI's own default.
- `cwd`: a project folder the peer may inspect. With `codex` (`approve=False`),
  Codex enforces a `read-only` sandbox. With `antigravity`, default mode is
  **advisory read-only, not sandboxed**, so avoid passing sensitive folders to
  `antigravity` unless you accept that writes are not hard-blocked.
- `approve`: allow the peer to make edits (`codex`: `workspace-write` sandbox;
  `antigravity`: `accept-edits`, not sandboxed). Default `False` uses sandboxed
  `read-only` on `codex`, and **advisory read-only, not sandboxed** on
  `antigravity`.
- `timeout`: seconds before abort.
- `rotate`: optional bool to opt in to automatic cross-provider fallback on
  quota or sign-in failure (default `None` uses `HANDOFF_ROTATE`, which is off
  by default).
- `allowed_backends`: optional list of provider names permitted to receive this
  request (defaults to `HANDOFF_ALLOWED_PROVIDERS` if set).

### Async pattern: collecting a background job

`handoff_start` returns immediately. Collect the result with `handoff_wait(job)`
(preferred), peek with `handoff_status(job)`, or wait on the `.done` sentinel
file from a background shell:

```sh
until [ -f ~/.cache/handoff-mcp/jobs/<id>.done ]; do sleep 10; done
```

Each job writes three files into `~/.cache/handoff-mcp/jobs/`:

| File | Written | Contains |
|------|---------|----------|
| `<id>.log` | live | streamed peer-agent output |
| `<id>.json` | on start + on finish | full job state (survives an MCP restart) |
| `<id>.done` | on finish only | terminal state marker to wait on |

If the server restarted mid-job, `handoff_status` reports `state: "orphaned"`
instead of staying `running` forever.

---

## Configuration (env vars)

| Var | Default | Purpose |
|-----|---------|---------|
| `HANDOFF_ROTATE` | *(off)* | Set to `1` to opt in to cross-provider fallback on quota/sign-in errors. |
| `HANDOFF_ALLOWED_PROVIDERS` | *(unset)* | Comma-separated allowlist of providers permitted to receive requests (e.g. `codex` or `codex,antigravity`). |
| `HANDOFF_CODEX_BIN` | `codex` | Path or name of the Codex binary. |
| `HANDOFF_AGY_BIN` | `agy` | Path or name of the Antigravity binary. |
| `HANDOFF_MODEL` | *(empty)* | Default model override for both backends. |
| `HANDOFF_TIMEOUT` | `600` | Default sync timeout (seconds). |
| `HANDOFF_JOB_TIMEOUT` | `1800` | Default background-job timeout (seconds). |
| `HANDOFF_IDLE_TIMEOUT` | `480` | Kill a stalled backend that prints nothing for this many seconds. |
| `HANDOFF_MCP_HOME` | `~/.cache/handoff-mcp` | Where job logs live. |

---

## How it works

All logic lives in `src/handoff_mcp/core.py`; the MCP server (`server.py`) and
CLI (`cli.py`) are thin wrappers.

- **Codex** is headless-native: we run `codex exec --json --skip-git-repo-check
  -s <sandbox> -o <last-message-file>`, stream JSONL events into a per-job log,
  and read the final answer from the `-o` file. The prompt is passed via stdin.
- **Antigravity** (`agy`) gates its stdout on `isatty()` (upstream bug: empty
  output in a non-TTY). We run it inside a pseudo-terminal and strip ANSI /
  spinner output. It also cannot prompt for tool permissions non-interactively
  (without `--dangerously-skip-permissions`, it stops before reading attached
  files), and `--mode plan` is prompt-level guidance rather than a hard write
  block. Attachments are copied into a temporary folder, but Antigravity runs
  are **advisory read-only, not sandboxed**.
- **Async jobs** run on background threads writing to a log file, so
  `handoff_status` can return live progress and the final result across tool
  calls.
- **Stall detection:** a backend that prints nothing for `HANDOFF_IDLE_TIMEOUT`
  seconds (default 480) is killed with a stalled error instead of waiting for
  the full job timeout.

## Maintenance

The capability guide records its review date in `core.MODEL_INFO_UPDATED`.
Normal user output hides maintainer staleness warnings; maintainers can inspect
guidance age with `handoff --status --maintainer`, `handoff --guidance --maintainer`,
or debug logs.

## License

MIT
