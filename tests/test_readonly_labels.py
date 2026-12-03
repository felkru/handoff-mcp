"""Tests for Finding #22: honest read-only mode labeling for Antigravity vs Codex."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from handoff import cli, core  # noqa: E402


# Never read the real ~/.config/handoff/config.json: these tests assume the defaults.
_NO_CONFIG = mock.patch.dict(os.environ, {"HANDOFF_CONFIG": str(Path(tempfile.gettempdir()) / f"handoff-test-{os.getpid()}-none.json")})


def setUpModule() -> None:
    _NO_CONFIG.start()


def tearDownModule() -> None:
    _NO_CONFIG.stop()


def wait_for_job(job_id: str, timeout: float = 10.0) -> dict:
    """Poll a background job until it leaves the running state."""
    import time
    deadline = time.time() + timeout
    while True:
        status = core.get_job(job_id)
        if status["state"] != "running" or time.time() > deadline:
            return status
        time.sleep(0.05)


class TestReadOnlyLabels(unittest.TestCase):
    def test_mode_label_distinguishes_sandboxed_and_advisory(self) -> None:
        self.assertEqual(core.mode_label("codex", False), "read-only (sandboxed)")
        self.assertEqual(
            core.mode_label("antigravity", False),
            "advisory read-only, not sandboxed",
        )
        self.assertIn("workspace-write", core.mode_label("codex", True))
        self.assertIn("not sandboxed", core.mode_label("antigravity", True))

    def test_run_backend_result_includes_honest_mode_label(self) -> None:
        with mock.patch.dict(
            core._RUNNERS,
            {"codex": lambda p, **kw: "codex ok", "antigravity": lambda p, **kw: "agy ok"},
        ):
            codex_out = core.run_backend("codex", "review", approve=False)
            agy_out = core.run_backend("antigravity", "review", approve=False)

        self.assertIn("mode=read-only (sandboxed)", codex_out)
        self.assertIn("mode=advisory read-only, not sandboxed", agy_out)

    def test_rotated_async_job_updates_mode_to_actual_provider(self) -> None:
        def fake_codex(prompt, **kwargs):
            raise core.HandoffError("quota exceeded")

        def fake_agy(prompt, **kwargs):
            return "agy review"

        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.object(core, "JOBS_DIR", Path(tmp)),
                mock.patch.dict(core._RUNNERS, {"codex": fake_codex, "antigravity": fake_agy}),
            ):
                job_id = core.start_job("codex", "review", approve=False, rotate=True)
                status = wait_for_job(job_id)

        self.assertEqual(status["state"], "done")
        self.assertEqual(status["provider_used"], "antigravity")
        self.assertEqual(status["mode"], "advisory read-only, not sandboxed")
        self.assertIn("mode=advisory read-only, not sandboxed", status["result"])

    def test_cli_help_and_stderr_label_antigravity_honestly(self) -> None:
        help_text = cli.build_parser().format_help()
        self.assertIn("advisory read-only, not sandboxed", help_text)

        stdout = io.StringIO()
        stderr = io.StringIO()
        with (
            mock.patch.dict(core._RUNNERS, {"antigravity": lambda p, **kw: "done"}),
            mock.patch("sys.argv", ["handoff", "antigravity", "summarize"]),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            rc = cli.main()

        self.assertEqual(rc, 0)
        self.assertIn("advisory read-only, not sandboxed", stderr.getvalue())
        self.assertIn("advisory read-only, not sandboxed", stdout.getvalue())

    def test_backends_status_reports_read_only_enforcement(self) -> None:
        with mock.patch.object(core, "_which", return_value=None):
            st = core.backends_status()
        self.assertEqual(st["codex"]["read_only_enforcement"], "read-only (sandboxed)")
        self.assertEqual(
            st["antigravity"]["read_only_enforcement"],
            "advisory read-only, not sandboxed",
        )


if __name__ == "__main__":
    unittest.main()
