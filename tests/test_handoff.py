"""Tests for provider switching, the settings file and recipient naming.

Standard library only; the backends are fakes, so nothing is sent anywhere.
Run: python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from handoff import cli, core  # noqa: E402

ENV_KEYS = ("HANDOFF_ROTATE", "HANDOFF_ALLOWED_PROVIDERS", "HANDOFF_CONFIG", "XDG_CONFIG_HOME")


class FakeBackends:
    """Stand-ins for the provider CLIs: each call is recorded, answers are scripted."""

    def __init__(self, **behaviour):
        self.calls: list[str] = []
        self.behaviour = behaviour

    def runners(self) -> dict:
        def make(name):
            def run(prompt, **kwargs):
                self.calls.append(name)
                b = self.behaviour.get(name, "ok")
                if isinstance(b, Exception):
                    raise b
                return f"answer from {name}"
            return run
        return {name: make(name) for name in core.BACKENDS}


QUOTA = core.HandoffError("codex exited 1: You've hit your usage limit.")
SIGNIN = core.HandoffError("Not logged in. Please run codex login.")
TASK = core.HandoffError("codex exited 1: syntax error in the attached file")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = Path(self.tmp.name) / "config.json"
        env = {k: v for k, v in os.environ.items() if k not in ENV_KEYS}
        env["HANDOFF_CONFIG"] = str(self.cfg)
        env["HANDOFF_HOME"] = str(Path(self.tmp.name) / "home")
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write_config(self, data):
        self.cfg.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")

    def run_with(self, fakes: FakeBackends, backend="codex", **kwargs):
        with mock.patch.dict(core._RUNNERS, fakes.runners()):
            return core.run_backend(backend, "Review this public text", **kwargs)


class NoSwitchByDefault(Base):
    def test_quota_failure_stops_without_contacting_another_provider(self):
        fakes = FakeBackends(codex=QUOTA)
        with self.assertRaises(core.HandoffExhausted) as ctx:
            self.run_with(fakes)
        self.assertEqual(fakes.calls, ["codex"])
        self.assertIn("was not sent to another provider", str(ctx.exception))

    def test_signin_failure_stops_without_contacting_another_provider(self):
        fakes = FakeBackends(codex=SIGNIN)
        with self.assertRaises(core.HandoffExhausted):
            self.run_with(fakes)
        self.assertEqual(fakes.calls, ["codex"])

    def test_rotation_off_reports_default_source(self):
        self.assertEqual(core.rotation_setting(None), (False, "default (off)"))

    def test_task_failure_never_switches_even_with_rotation_on(self):
        self.write_config({"rotate": True, "providers": list(core.BACKENDS)})
        fakes = FakeBackends(codex=TASK)
        with self.assertRaises(core.HandoffError) as ctx:
            self.run_with(fakes)
        self.assertNotIsInstance(ctx.exception, core.HandoffExhausted)
        self.assertEqual(fakes.calls, ["codex"])


class SwitchOnlyWhenAllowed(Base):
    def test_config_file_turns_switching_on(self):
        self.write_config({"rotate": True, "providers": ["codex", "antigravity"]})
        fakes = FakeBackends(codex=QUOTA)
        out = self.run_with(fakes)
        self.assertEqual(fakes.calls, ["codex", "antigravity"])
        self.assertTrue(out.startswith("[handoff: provider=antigravity, rotated from codex,"))
        on, source = core.rotation_setting(None)
        self.assertTrue(on)
        self.assertIn("config file", source)

    def test_config_provider_list_limits_switching(self):
        self.write_config({"rotate": True, "providers": ["codex"]})
        fakes = FakeBackends(codex=QUOTA)
        with self.assertRaises(core.HandoffExhausted) as ctx:
            self.run_with(fakes)
        self.assertEqual(fakes.calls, ["codex"])
        self.assertIn("not in allowed providers", str(ctx.exception))

    def test_config_provider_list_blocks_direct_requests_elsewhere(self):
        self.write_config({"providers": ["codex"]})
        fakes = FakeBackends()
        with self.assertRaises(core.HandoffError):
            self.run_with(fakes, backend="antigravity")
        self.assertEqual(fakes.calls, [])

    def test_env_off_overrides_config_on(self):
        self.write_config({"rotate": True, "providers": ["codex", "antigravity"]})
        os.environ["HANDOFF_ROTATE"] = "0"
        fakes = FakeBackends(codex=QUOTA)
        with self.assertRaises(core.HandoffExhausted):
            self.run_with(fakes)
        self.assertEqual(fakes.calls, ["codex"])
        self.assertEqual(core.rotation_setting(None)[1], "HANDOFF_ROTATE environment variable")

    def test_env_on_switches_within_env_allowlist(self):
        os.environ["HANDOFF_ROTATE"] = "1"
        os.environ["HANDOFF_ALLOWED_PROVIDERS"] = "codex,antigravity"
        fakes = FakeBackends(codex=SIGNIN)
        out = self.run_with(fakes)
        self.assertEqual(fakes.calls, ["codex", "antigravity"])
        self.assertIn("provider=antigravity", out)

    def test_flag_off_overrides_env_on(self):
        os.environ["HANDOFF_ROTATE"] = "1"
        fakes = FakeBackends(codex=QUOTA)
        with self.assertRaises(core.HandoffExhausted):
            self.run_with(fakes, rotate=False)
        self.assertEqual(fakes.calls, ["codex"])

    def test_flag_on_respects_flag_allowlist(self):
        fakes = FakeBackends(codex=QUOTA)
        with self.assertRaises(core.HandoffExhausted):
            self.run_with(fakes, rotate=True, allowed_backends=["codex"])
        self.assertEqual(fakes.calls, ["codex"])

    def test_flag_allowlist_overrides_config_allowlist(self):
        self.write_config({"rotate": True, "providers": ["codex", "antigravity"]})
        fakes = FakeBackends(codex=QUOTA)
        with self.assertRaises(core.HandoffExhausted):
            self.run_with(fakes, allowed_backends="codex")
        self.assertEqual(fakes.calls, ["codex"])


class BrokenConfig(Base):
    def test_wrong_type_is_ignored_and_reported(self):
        self.write_config({"rotate": "yes", "providers": ["codex", "antigravity"]})
        fakes = FakeBackends(codex=QUOTA)
        with self.assertRaises(core.HandoffExhausted):
            self.run_with(fakes)
        self.assertEqual(fakes.calls, ["codex"])
        status = core.rotation_status()
        self.assertFalse(status["switch_on_quota_or_signin_failure"])
        self.assertIn("must be true or false", status["config_problem"])

    def test_invalid_json_is_ignored_and_reported(self):
        self.write_config('{"rotate": true,')
        self.assertEqual(core.rotation_setting(None), (False, "default (off)"))
        self.assertIn("not valid JSON", core.load_config()[1])

    def test_unknown_provider_is_ignored_and_reported(self):
        self.write_config({"rotate": True, "providers": ["codex", "someone-else"]})
        self.assertFalse(core.resolve_rotation(None))
        self.assertIn("unknown provider", core.load_config()[1])


class RecipientNamed(Base):
    def test_result_names_the_provider(self):
        out = self.run_with(FakeBackends())
        self.assertTrue(out.startswith("[handoff: provider=codex, mode=read-only (sandboxed)]"))

    def test_cli_prints_recipient_and_setting_source(self):
        self.write_config({"rotate": True, "providers": ["codex", "antigravity"]})
        fakes = FakeBackends()
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(core._RUNNERS, fakes.runners()), \
                mock.patch.object(sys, "argv", ["handoff", "codex", "Say OK"]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = cli.main()
        self.assertEqual(rc, 0)
        self.assertIn("Recipient: codex", err.getvalue())
        self.assertIn("fallback: on (config file", err.getvalue())
        self.assertIn("[handoff: provider=codex,", out.getvalue())

    def test_status_shows_effective_setting_and_source(self):
        self.write_config({"rotate": True, "providers": ["codex", "antigravity"]})
        r = core.rotation_status()
        self.assertTrue(r["switch_on_quota_or_signin_failure"])
        self.assertIn("config file", r["set_by"])
        self.assertEqual(r["providers"], ["codex", "antigravity"])
        self.assertTrue(r["config_file_exists"])


if __name__ == "__main__":
    unittest.main()
