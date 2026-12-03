"""Tests for Finding #21: opt-in cross-provider fallback, allowlist, and provider attribution."""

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


class TestRotationAndAllowlist(unittest.TestCase):
    def setUp(self) -> None:
        self._env_backup = {
            k: os.environ.get(k)
            for k in ("HANDOFF_ROTATE", "HANDOFF_ALLOWED_PROVIDERS")
        }
        os.environ.pop("HANDOFF_ROTATE", None)
        os.environ.pop("HANDOFF_ALLOWED_PROVIDERS", None)

    def tearDown(self) -> None:
        for k, v in self._env_backup.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_default_no_cross_provider_fallback_on_quota(self) -> None:
        calls: list[str] = []

        def fake_codex(prompt, **kwargs):
            calls.append("codex")
            raise core.HandoffError("429 usage limit exceeded")

        def fake_agy(prompt, **kwargs):
            calls.append("antigravity")
            return "unexpected fallback"

        with mock.patch.dict(core._RUNNERS, {"codex": fake_codex, "antigravity": fake_agy}):
            with self.assertRaises(core.HandoffExhausted) as ctx:
                core.run_backend("codex", "check this text")

        self.assertEqual(calls, ["codex"])
        msg = str(ctx.exception)
        self.assertIn("codex", msg)
        self.assertIn("Cross-provider fallback is off by default", msg)
        self.assertIn("--rotate", msg)
        self.assertIn("handoff --status", msg)

    def test_default_no_fallback_on_auth_failure(self) -> None:
        calls: list[str] = []

        def fake_codex(prompt, **kwargs):
            calls.append("codex")
            raise core.HandoffError("not logged in: session expired")

        def fake_agy(prompt, **kwargs):
            calls.append("antigravity")
            return "should not be called"

        with mock.patch.dict(core._RUNNERS, {"codex": fake_codex, "antigravity": fake_agy}):
            with self.assertRaises(core.HandoffExhausted):
                core.run_backend("codex", "review draft")

        self.assertEqual(calls, ["codex"])

    def test_opt_in_rotate_param_rotates_and_records_provider(self) -> None:
        calls: list[str] = []

        def fake_codex(prompt, **kwargs):
            calls.append("codex")
            raise core.HandoffError("rate limit reached")

        def fake_agy(prompt, **kwargs):
            calls.append("antigravity")
            return "looks good"

        with mock.patch.dict(core._RUNNERS, {"codex": fake_codex, "antigravity": fake_agy}):
            result = core.run_backend("codex", "review draft", rotate=True)

        self.assertEqual(calls, ["codex", "antigravity"])
        self.assertIn("provider=antigravity", result)
        self.assertIn("rotated from codex", result)
        self.assertIn("looks good", result)

    def test_opt_in_env_var_enables_rotation_and_flag_can_override(self) -> None:
        os.environ["HANDOFF_ROTATE"] = "1"
        calls: list[str] = []

        def fake_codex(prompt, **kwargs):
            calls.append("codex")
            raise core.HandoffError("quota exceeded")

        def fake_agy(prompt, **kwargs):
            calls.append("antigravity")
            return "env rotated ok"

        with mock.patch.dict(core._RUNNERS, {"codex": fake_codex, "antigravity": fake_agy}):
            result = core.run_backend("codex", "review draft")
            self.assertEqual(calls, ["codex", "antigravity"])
            self.assertIn("provider=antigravity", result)

            calls.clear()
            with self.assertRaises(core.HandoffExhausted):
                core.run_backend("codex", "review draft", rotate=False)
            self.assertEqual(calls, ["codex"])

    def test_allowlist_blocks_unapproved_requested_and_fallback_provider(self) -> None:
        calls: list[str] = []

        def fake_codex(prompt, **kwargs):
            calls.append("codex")
            raise core.HandoffError("quota exceeded")

        def fake_agy(prompt, **kwargs):
            calls.append("antigravity")
            return "should not run"

        with mock.patch.dict(core._RUNNERS, {"codex": fake_codex, "antigravity": fake_agy}):
            # Requested provider not in allowlist -> rejected before calling any backend
            with self.assertRaises(core.HandoffError) as ctx:
                core.run_backend("antigravity", "hi", allowed_backends=["codex"])
            self.assertEqual(calls, [])
            self.assertIn("not in the allowed providers list", str(ctx.exception))

            # Rotation enabled, but allowlist only allows codex -> must NOT contact antigravity
            with self.assertRaises(core.HandoffExhausted) as ctx2:
                core.run_backend("codex", "hi", rotate=True, allowed_backends=["codex"])
            self.assertEqual(calls, ["codex"])
            self.assertIn("not in allowed providers", str(ctx2.exception))

    def test_allowlist_env_var_blocks_unapproved_provider(self) -> None:
        os.environ["HANDOFF_ROTATE"] = "1"
        os.environ["HANDOFF_ALLOWED_PROVIDERS"] = "codex"
        calls: list[str] = []

        def fake_codex(prompt, **kwargs):
            calls.append("codex")
            raise core.HandoffError("429 too many requests")

        def fake_agy(prompt, **kwargs):
            calls.append("antigravity")
            return "nope"

        with mock.patch.dict(core._RUNNERS, {"codex": fake_codex, "antigravity": fake_agy}):
            with self.assertRaises(core.HandoffExhausted):
                core.run_backend("codex", "secret policy draft")

        self.assertEqual(calls, ["codex"])

    def test_result_records_provider_without_prompt_leak_in_stderr(self) -> None:
        def fake_codex(prompt, **kwargs):
            return "all clear"

        stdout = io.StringIO()
        stderr = io.StringIO()
        with (
            mock.patch.dict(core._RUNNERS, {"codex": fake_codex}),
            mock.patch("sys.argv", ["handoff", "codex", "SENSITIVE_DRAFT_TOKEN_99"]),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            rc = cli.main()

        self.assertEqual(rc, 0)
        self.assertIn("provider=codex", stdout.getvalue())
        self.assertIn("all clear", stdout.getvalue())
        self.assertIn("Recipient: codex", stderr.getvalue())
        self.assertNotIn("SENSITIVE_DRAFT_TOKEN_99", stderr.getvalue())

    def test_async_job_records_provider_used(self) -> None:
        def fake_codex(prompt, **kwargs):
            raise core.HandoffError("usage limit reached")

        def fake_agy(prompt, **kwargs):
            return "async rotated answer"

        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.object(core, "JOBS_DIR", Path(tmp)),
                mock.patch.dict(core._RUNNERS, {"codex": fake_codex, "antigravity": fake_agy}),
            ):
                job_id = core.start_job("codex", "check", rotate=True)
                status = wait_for_job(job_id)

        self.assertEqual(status["state"], "done")
        self.assertEqual(status["backend"], "codex")
        self.assertEqual(status["provider_used"], "antigravity")
        self.assertIn("provider=antigravity", status["result"])


if __name__ == "__main__":
    unittest.main()
