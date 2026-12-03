"""`handoff` CLI: hand a task to another AI's command-line tool.

Examples:
    handoff codex "review this for bugs" -f src/core.py
    handoff antigravity "what's wrong with this UI?" -f screenshot.png
    handoff gemini "summarize this PDF" -f report.pdf
    handoff codex "refactor to async" -f app.py --approve
    handoff --status
    handoff --guidance
"""

from __future__ import annotations

import argparse
import json
import sys
import time

from handoff import core


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="handoff",
        description="Hand a task to another AI's command-line tool (codex, antigravity "
        "or gemini) and print its answer, naming the AI that answered. The prompt and attached "
        "files go to that AI's company. Separate quota pools; independent second opinions.",
    )
    p.add_argument("backend", nargs="?", choices=list(core.BACKENDS),
                   help="Which peer agent to use.")
    p.add_argument("prompt", nargs="?", help="Prompt for the peer agent.")
    p.add_argument("-f", "--file", action="append", default=[], dest="files",
                   help="Attach a file (repeatable).")
    p.add_argument("-m", "--model", default="", help="Model id override.")
    p.add_argument("-e", "--effort", default="",
                   help="Codex reasoning effort (low|medium|high|xhigh|max); overrides ~/.codex/config.toml "
                        "(needed when that sets a value the chosen model rejects, e.g. 'none').")
    p.add_argument("-C", "--cwd", default=None,
                   help="Project directory the agent may inspect. Note: codex enforces a "
                        "read-only sandbox by default; gemini uses the Gemini CLI's read-only plan "
                        "mode (not an OS sandbox); antigravity is advisory read-only, not sandboxed, "
                        "so avoid passing sensitive folders to antigravity.")
    p.add_argument("--approve", action="store_true",
                   help="Allow the agent to make edits. Default without --approve: codex "
                        "uses read-only (sandboxed); gemini uses plan mode (read-only tools only); "
                        "antigravity is advisory read-only, not sandboxed (plan mode is guidance "
                        "only, not a hard write block).")
    p.add_argument("--rotate", action=argparse.BooleanOptionalAction, default=None,
                   help="Allow automatic fallback to another provider on quota or sign-in failure. "
                        "Default: off. Also set by HANDOFF_ROTATE=1/0 or \"rotate\" in "
                        "~/.config/handoff/config.json (the flag wins, then the variable, then the file).")
    p.add_argument("--allow-provider", action="append", default=None, dest="allowed_backends",
                   help="Restrict which providers may receive this request (repeatable or "
                        "comma-separated, e.g. --allow-provider codex; also via HANDOFF_ALLOWED_PROVIDERS "
                        "or \"providers\" in ~/.config/handoff/config.json).")
    p.add_argument("--timeout", type=int, default=core.DEFAULT_TIMEOUT,
                   help="Seconds before abort.")
    p.add_argument("--async", action="store_true", dest="is_async",
                   help="Run as a background job, tailing status until done.")
    p.add_argument("--status", action="store_true",
                   help="Print backend install/sign-in status and next actions, then exit.")
    p.add_argument("--guidance", action="store_true",
                   help="Print the provider capability and routing guide, then exit.")
    p.add_argument("--maintainer", action="store_true",
                   help="Include maintainer diagnostics (such as guidance age) with "
                        "--status or --guidance.")
    return p


def _apply_effort(args) -> None:
    # Passed to codex through the environment, so background jobs (which inherit it) get it too.
    if getattr(args, "effort", ""):
        import os
        os.environ["HANDOFF_CODEX_EFFORT"] = args.effort


def _recipient_notice(args) -> str:
    _, problem = core.load_config()
    if problem:
        print(f"warning: {problem}", file=sys.stderr)
    allowlist = core.parse_allowed_backends(args.allowed_backends)
    core._check_provider_allowed(args.backend, allowlist)
    use_rotation, source = core.rotation_setting(args.rotate)
    mode = core.mode_label(args.backend, args.approve)
    if use_rotation:
        allowed_label = ", ".join(allowlist) if allowlist is not None else ", ".join(core.DEFAULT_ROTATION_POOL)
        fallback_desc = f"fallback: on ({source}), allowed providers: {allowed_label}"
    else:
        fallback_desc = f"fallback: off ({source}), only this provider"
    company = core.PROVIDER_COMPANY.get(args.backend, "")
    who = f"{args.backend} ({company})" if company else args.backend
    return f"Recipient: {who}; mode: {mode}; {fallback_desc}"


def _run_async(args) -> int:
    job_id = core.start_job(
        args.backend, args.prompt, files=args.files, model=args.model,
        cwd=args.cwd, approve=args.approve, rotate=args.rotate,
        allowed_backends=args.allowed_backends,
    )
    print(f"job {job_id} ({args.backend}) started", file=sys.stderr)
    seen = 0
    while True:
        job = core.get_job(job_id, tail=200)
        lines = job["log_tail"].splitlines()
        for line in lines[seen:]:
            print(line, file=sys.stderr)
        seen = len(lines)
        if job["state"] != "running":
            if job["state"] == "done":
                print(job["result"])
                return 0
            print(f"error: {job['error']}", file=sys.stderr)
            return 1
        time.sleep(2)


def main() -> int:
    args = build_parser().parse_args()
    _apply_effort(args)

    if args.status:
        print(json.dumps(core.backends_status(include_maintainer=args.maintainer), indent=2))
        return 0
    if args.guidance:
        parts: list[str] = []
        if args.maintainer:
            parts.append(core.staleness_banner())
        head = core.quota_headroom()
        if head:
            parts.append(head)
        parts.append(core.ROUTING_GUIDE)
        print("\n\n".join(parts))
        return 0

    if not args.backend or not args.prompt:
        print("error: need BACKEND and PROMPT (or --status / --guidance).\n"
              f"backends: {', '.join(core.BACKENDS)}", file=sys.stderr)
        return 2

    try:
        print(_recipient_notice(args), file=sys.stderr)
        if args.is_async:
            return _run_async(args)
        result = core.run_backend(
            args.backend, args.prompt, files=args.files, model=args.model,
            cwd=args.cwd, approve=args.approve, timeout=args.timeout,
            rotate=args.rotate, allowed_backends=args.allowed_backends,
        )
    except core.HandoffError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
