# handoff

A command-line tool (`handoff`) that lets your AI assistant send a prompt to
another local AI CLI (OpenAI **Codex**, Google **Antigravity** or Google
**Gemini CLI**) and print the
answer, with the name of the AI that wrote it.

> **Formerly handoff-mcp.** Until December 2026 this package also shipped an MCP
> server (`handoff-mcp`). That server is gone; the `handoff` command does the
> same work. If you registered it with `claude mcp add handoff -- handoff-mcp`,
> remove it with `claude mcp remove handoff` and let your AI call `handoff` in
> the shell instead. Reinstalling from this folder with
> `uv tool uninstall handoff-mcp && uv tool install --force .` replaces the old
> install. CU mac ships its own copy of `handoff` (see below).

Why you might use it:

- **Independent second opinion:** ask a different provider to review a draft,
  argument, plan, or code diff.
- **Separate account limits:** Codex uses your OpenAI / ChatGPT CLI account;
  Antigravity and the Gemini CLI use your Google account (the Gemini CLI can
  also use Vertex AI in your own Google Cloud project), separate from your main
  assistant.
- **PDF and image review:** Antigravity and Gemini accept PDFs, screenshots, and
  diagrams; Codex accepts text files and images.
- **Long jobs:** `--async` streams the other AI's progress while it works.

---

## Backends and capabilities

Guidance reviewed as of **2026-11-24** (see [Maintenance](#maintenance)).

| | **codex** (`codex exec`) | **antigravity** (`agy`) | **gemini** (`gemini`) |
|---|---|---|---|
| Account | Separate OpenAI / ChatGPT CLI sign-in (`codex login`) | Separate Google CLI sign-in (`agy`) | Gemini CLI's own Google sign-in or API key, or Vertex AI in your Google Cloud project |
| Attachments | Plain text files and images (not PDFs) | Plain text files, images, and PDFs | Plain text files, images, and PDFs |
| Default read-only mode | **read-only (sandboxed)** (Codex enforces a read-only sandbox) | **advisory read-only, not sandboxed** (plan mode is guidance only, not a hard write block) | **read-only (Gemini CLI plan mode, not an OS sandbox)**: the CLI offers only read-only tools |
| Good fit for | Reviewing text, drafts, arguments, and code; read-only folder inspection | Reviewing PDFs, screenshots, diagrams, and very large files | The same reviews as antigravity, for example when `agy` is not signed in |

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
  material to more than one provider, you can opt in to switching and restrict
  which providers may receive requests, once in a settings file (below) or per
  shell or request with `HANDOFF_ROTATE=1` / `--rotate` and
  `HANDOFF_ALLOWED_PROVIDERS=codex,antigravity` / `--allow-provider`.
- **Provider and mode in every result:** every result starts with a header
  showing the exact provider actually used and its execution mode, for example:
  `[handoff: provider=codex, mode=read-only (sandboxed)]` or
  `[handoff: provider=antigravity, mode=advisory read-only, not sandboxed]`.
- **Gemini read-only mode:** `handoff gemini` runs `gemini --approval-mode plan`,
  in which the Gemini CLI offers only read-only tools. A test asking it to write
  a file and run a shell command wrote nothing (December 2026). It is the CLI's
  own rule, not an operating-system sandbox, and the CLI may keep plan notes in
  its own `~/.gemini/tmp` folder. `--approve` switches to `auto_edit`.
- **Antigravity read-only limit:** `agy` cannot prompt for tool permissions
  non-interactively, so `handoff` passes `--dangerously-skip-permissions` with
  `--mode plan`. Testing showed that `--mode plan` does not block file writes.
  Keep Antigravity inputs to approved material and avoid passing sensitive
  folders via `-C`/`cwd` unless you accept that writes are not hard-blocked.

### Settings file: decide once whether handoff may switch

`~/.config/handoff/config.json` (or `$XDG_CONFIG_HOME/handoff/config.json`, or
the path in `HANDOFF_CONFIG`) keeps the choice, so it doesn't depend on which
shell your AI runs in:

```json
{"rotate": true, "providers": ["codex", "antigravity"]}
```

- `rotate`: `true` lets handoff try the next allowed provider when the one you
  named is out of quota or signed out; `false` or no file means it stops and
  tells you. Errors in the task itself never switch.
- `providers`: the AIs handoff may send to at all. It also limits direct
  requests: `handoff gemini ...` fails if `gemini` isn't listed. With
  switching on and no list, handoff switches only between codex and
  antigravity; gemini joins only when you list it.
- `gemini`: optional Vertex AI settings for the gemini backend (see setup).

For each setting the command-line flag wins, then the environment variable,
then this file, then the default (off, no list). A file with a wrong value is
ignored as a whole (so switching stays off) and `handoff --status` says what is
wrong. `handoff --status` always shows the effective setting under `rotation`
and what set it (`set_by`).

---

## Fresh-user setup (macOS)

### Prerequisites

You need:
- macOS Terminal
- Python 3.9 or newer (macOS's `/usr/bin/python3` from the Command Line Tools is enough; `handoff` uses only
  the standard library), or `uv` (`brew install uv`) to install it as a tool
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

**Gemini CLI (Google):**
```bash
brew install gemini-cli
gemini                    # run once, sign in with your Google account, then quit
```
Or use Vertex AI in your own Google Cloud project (billed to that project):
```bash
gcloud auth application-default login
```
and add your project to `~/.config/handoff/config.json`:
```json
{"gemini": {"vertex_project": "YOUR-PROJECT-ID", "vertex_location": "global"}}
```
handoff then runs the Gemini CLI with `GOOGLE_GENAI_USE_VERTEXAI=true`,
`GOOGLE_CLOUD_PROJECT` and `GOOGLE_CLOUD_LOCATION` set (location defaults to
`global`). Docs: https://geminicli.com/docs/

### 2. Install `handoff`

With CU mac: nothing to do. CU mac installs `~/.local/bin/handoff`, a small
wrapper that runs the copy inside the app with macOS's own Python, and updates
it with the app. It never replaces a `handoff` you installed yourself.

Without CU mac, from a local checkout of this repository:
```bash
uv tool install --force .
```
or without installing anything: `python3 -m handoff --status` from the `src`
folder.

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
handoff gemini "Reply with OK"
```

---

## CLI usage

```bash
# Review a text or code file with Codex (sandboxed read-only by default)
handoff codex "Review this draft for unclear claims" -f draft.md

# PDF review with the Gemini CLI (plan mode: read-only tools only)
handoff gemini "List the deadlines in this PDF" -f document.pdf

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

## Long jobs

`handoff ... --async` starts the request as a background job inside the same
`handoff` process and streams its progress to stderr until it is done; the
answer goes to stdout. For work your own AI should not wait on, run `handoff`
in the background of your shell and redirect its output to a file.

Job logs live in `~/.cache/handoff/jobs/` (`<id>.log` live output, `<id>.json`
state, `<id>.done` once finished).

---

## Configuration (env vars)

| Var | Default | Purpose |
|-----|---------|---------|
| `HANDOFF_ROTATE` | *(unset)* | `1` turns cross-provider fallback on, `0` off, for this shell; overrides the settings file. |
| `HANDOFF_ALLOWED_PROVIDERS` | *(unset)* | Comma-separated allowlist of providers permitted to receive requests (e.g. `codex` or `codex,antigravity`); overrides the settings file. |
| `HANDOFF_CONFIG` | `~/.config/handoff/config.json` | Path of the settings file. |
| `HANDOFF_CODEX_BIN` | `codex` | Path or name of the Codex binary. |
| `HANDOFF_AGY_BIN` | `agy` | Path or name of the Antigravity binary. |
| `HANDOFF_GEMINI_BIN` | `gemini` | Path or name of the Gemini CLI binary. |
| `HANDOFF_MODEL` | *(empty)* | Default model override for both backends. |
| `HANDOFF_TIMEOUT` | `600` | Default sync timeout (seconds). |
| `HANDOFF_JOB_TIMEOUT` | `1800` | Default background-job timeout (seconds). |
| `HANDOFF_IDLE_TIMEOUT` | `480` | Kill a stalled backend that prints nothing for this many seconds. |
| `HANDOFF_HOME` | `~/.cache/handoff` | Where job logs live (`HANDOFF_MCP_HOME` still works). |

---

## How it works

All logic lives in `src/handoff/core.py`; the CLI (`cli.py`) is a thin wrapper.
`python -m handoff` runs the same CLI.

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
- **Gemini CLI** runs as a plain subprocess: `gemini --skip-trust
  --approval-mode plan -o json -p <prompt>` in a temporary folder holding copies
  of the attachments (referenced as `@file`); handoff reads `response` (or
  `error`) from the JSON it prints.
- **Async jobs** (`--async`) run on a background thread writing to a log file,
  which the CLI tails until the job is done.
- **Stall detection:** a backend that prints nothing for `HANDOFF_IDLE_TIMEOUT`
  seconds (default 480) is killed with a stalled error instead of waiting for
  the full job timeout.

## Tests

Standard library only, no network (the backends are fakes):
```bash
python3 -m unittest discover -s tests -v
```

## Maintenance

The capability guide records its review date in `core.MODEL_INFO_UPDATED`.
Normal user output hides maintainer staleness warnings; maintainers can inspect
guidance age with `handoff --status --maintainer`, `handoff --guidance --maintainer`,
or debug logs.

## License

MIT
