"""Tests for Finding #20: actionable --status, maintainer-only staleness, capability guidance, README."""

from __future__ import annotations

import io
import tempfile
import json
import os
import subprocess
import unittest
from contextlib import redirect_stdout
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


class TestStatusAndGuidance(unittest.TestCase):
    def test_missing_tools_give_precise_install_and_signin_next_actions(self) -> None:
        with mock.patch.object(core, "_which", return_value=None):
            st = core.backends_status()

        self.assertNotIn("staleness", st)
        for name, expected_cmd, expected_url, expected_signin in (
            ("codex", "brew install codex", "https://developers.openai.com/codex/cli", "codex login"),
            ("antigravity", "brew install --cask antigravity-cli", "https://antigravity.google/docs/getting-started", "agy"),
        ):
            info = st[name]
            self.assertFalse(info["installed"])
            self.assertFalse(info["ready"])
            self.assertIn(expected_cmd, info["install_command"])
            self.assertEqual(info["install_docs"], expected_url)
            self.assertEqual(info["signin_command"], expected_signin)
            self.assertIn(expected_cmd, info["next_action"])
            self.assertIn(expected_url, info["next_action"])
            self.assertIn(expected_signin, info["next_action"])

    def test_codex_not_logged_in_and_expired_are_not_marked_ready(self) -> None:
        self.assertFalse(core._codex_auth_ok(0, "Not logged in"))
        self.assertFalse(core._codex_auth_ok(1, "Logged in session expired"))
        self.assertFalse(core._codex_auth_ok(1, "Not logged in"))
        self.assertTrue(core._codex_auth_ok(0, "Logged in using ChatGPT"))

        def fake_run(cmd, **kwargs):
            if "--version" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout="codex-cli 0.172.0\n", stderr="")
            return subprocess.CompletedProcess(cmd, 1, stdout="Not logged in\n", stderr="")

        with (
            mock.patch.object(core, "_which", side_effect=lambda b: "/opt/homebrew/bin/codex" if b == core.CODEX_BIN else None),
            mock.patch.object(core.subprocess, "run", side_effect=fake_run),
        ):
            st = core.backends_status()

        codex = st["codex"]
        self.assertTrue(codex["installed"])
        self.assertFalse(codex["authed"])
        self.assertFalse(codex["ready"])
        self.assertIn("codex login", codex["next_action"])

    def test_antigravity_installed_without_auth_gives_signin_action(self) -> None:
        def fake_run(cmd, **kwargs):
            return subprocess.CompletedProcess(cmd, 0, stdout="1.5.16\n", stderr="")

        with (
            mock.patch.object(core, "_which", side_effect=lambda b: "/opt/homebrew/bin/agy" if b == core.AGY_BIN else None),
            mock.patch.object(core.subprocess, "run", side_effect=fake_run),
            mock.patch.object(Path, "exists", return_value=False),
            mock.patch.dict(os.environ, {}, clear=False),
        ):
            os.environ.pop("ANTIGRAVITY_API_KEY", None)
            st = core.backends_status()

        agy = st["antigravity"]
        self.assertTrue(agy["installed"])
        self.assertFalse(agy["authed"])
        self.assertFalse(agy["ready"])
        self.assertIn("agy", agy["next_action"])

    def test_maintainer_staleness_hidden_by_default_and_shown_with_flag(self) -> None:
        with (
            mock.patch.object(core, "MODEL_INFO_UPDATED", "2020-01-01"),
            mock.patch.object(core, "_which", return_value=None),
            mock.patch.object(core, "quota_headroom", return_value=""),
        ):
            # Default --status hides maintainer warning
            out_default = io.StringIO()
            with mock.patch("sys.argv", ["handoff", "--status"]), redirect_stdout(out_default):
                self.assertEqual(cli.main(), 0)
            parsed = json.loads(out_default.getvalue())
            self.assertNotIn("staleness", parsed)
            self.assertNotIn("MAINTAINER ACTION", out_default.getvalue())

            # --status --maintainer shows it
            out_maint = io.StringIO()
            with mock.patch("sys.argv", ["handoff", "--status", "--maintainer"]), redirect_stdout(out_maint):
                self.assertEqual(cli.main(), 0)
            parsed_maint = json.loads(out_maint.getvalue())
            self.assertIn("staleness", parsed_maint)
            self.assertIn("MAINTAINER ACTION", parsed_maint["staleness"])

            # Default --guidance hides maintainer warning
            guide_default = io.StringIO()
            with mock.patch("sys.argv", ["handoff", "--guidance"]), redirect_stdout(guide_default):
                self.assertEqual(cli.main(), 0)
            self.assertNotIn("MAINTAINER ACTION", guide_default.getvalue())

            # --guidance --maintainer shows it
            guide_maint = io.StringIO()
            with mock.patch("sys.argv", ["handoff", "--guidance", "--maintainer"]), redirect_stdout(guide_maint):
                self.assertEqual(cli.main(), 0)
            self.assertIn("MAINTAINER ACTION", guide_maint.getvalue())


    def test_guidance_and_readme_avoid_brittle_comparisons_and_forbidden_punctuation(self) -> None:
        self.assertNotIn("Terminal-Bench", core.ROUTING_GUIDE)
        self.assertNotIn("Fable", core.ROUTING_GUIDE)
        self.assertNotIn("\u2014", core.ROUTING_GUIDE)  # no em dash
        self.assertNotIn("\u00b7", core.ROUTING_GUIDE)  # no middle dot
        self.assertNotIn("\u2022", core.ROUTING_GUIDE)  # no bullet dot

        readme = Path(__file__).resolve().parent.parent.joinpath("README.md").read_text(encoding="utf-8")
        self.assertNotIn("~/Documents/programming/handoff-mcp", readme)
        self.assertNotIn("Terminal-Bench", readme)
        self.assertNotIn("Fable", readme)
        self.assertNotIn("\u2014", readme)
        self.assertNotIn("\u00b7", readme)
        self.assertIn("advisory read-only, not sandboxed", readme)
        self.assertIn("--rotate", readme)
        self.assertIn("HANDOFF_ALLOWED_PROVIDERS", readme)


if __name__ == "__main__":
    unittest.main()
