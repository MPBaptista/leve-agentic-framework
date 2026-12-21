"""Tests for the configuration helpers. Run: python3 -m unittest discover -s tests -p 'test_*.py'"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
import configure_leve  # noqa: E402
import configure_pi  # noqa: E402
import leveconfig  # noqa: E402
import project_policy  # noqa: E402


class Args:
    light = "splash/local/qwen4"
    repo = "/opt/leve"


class ConfigureLeveTests(unittest.TestCase):
    def test_update_env_text_preserves_comments_and_other_keys(self):
        text = "# comment\nLEVE_BACKEND=llama.cpp\nLEVE_DEEP_MODEL=old\nLEVE_LIGHT_MODEL=old\nCUSTOM=keep\n"
        out = configure_leve.update_env_text(
            text,
            {"LEVE_BACKEND": None, "LEVE_DEEP_MODEL": None, "LEVE_LIGHT_MODEL": "splash/local/qwen4"},
        )
        self.assertIn("# comment", out)
        self.assertNotIn("LEVE_BACKEND", out)
        self.assertNotIn("LEVE_DEEP_MODEL", out)
        self.assertIn("LEVE_LIGHT_MODEL=splash/local/qwen4", out)
        self.assertIn("CUSTOM=keep", out)
        # Idempotent: applying the same updates again gives the same text.
        same = {"LEVE_BACKEND": None, "LEVE_DEEP_MODEL": None, "LEVE_LIGHT_MODEL": "splash/local/qwen4"}
        self.assertEqual(configure_leve.update_env_text(out, same), out)

    def test_obsolete_backend_keys_are_removed(self):
        self.assertIn("LEVE_BACKEND", configure_leve.OBSOLETE_KEYS)
        self.assertIn("LEVE_DEEP_MODEL", configure_leve.OBSOLETE_KEYS)
        self.assertIn("LEVE_ALLOW_NETWORK", configure_leve.OBSOLETE_KEYS)
        self.assertNotIn("LEVE_LIGHT_MODEL", configure_leve.OBSOLETE_KEYS)


class ConfigurePiTests(unittest.TestCase):
    def test_sets_models_and_tools_per_role_without_pinning_deep_model(self):
        out = configure_pi.merged({}, Args())
        overrides = out["subagents"]["agentOverrides"]
        self.assertNotIn("defaultProvider", out)
        self.assertNotIn("defaultModel", out)
        self.assertEqual(overrides["worker"]["model"], "splash/local/qwen4")
        self.assertEqual(overrides["scout"]["model"], "splash/local/qwen4")
        self.assertEqual(overrides["reviewer"]["model"], "inherit")
        self.assertEqual(overrides["oracle"]["model"], "inherit")
        self.assertIsInstance(overrides["worker"]["tools"], list)
        self.assertIn("edit", overrides["worker"]["tools"])
        for read_only in ("scout", "reviewer", "oracle"):
            self.assertNotIn("edit", overrides[read_only]["tools"])
            self.assertNotIn("bash", overrides[read_only]["tools"])

    def test_is_idempotent_and_keeps_unrelated_keys_and_session_model(self):
        base = {
            "defaultProvider": "llama.cpp",
            "defaultModel": "some-session-model",
            "subagents": {"agentOverrides": {"worker": {"thinking": "low"}}},
        }
        once = configure_pi.merged(base, Args())
        twice = configure_pi.merged(once, Args())
        self.assertEqual(once, twice)
        self.assertEqual(once["defaultProvider"], "llama.cpp")
        self.assertEqual(once["defaultModel"], "some-session-model")
        self.assertEqual(once["subagents"]["agentOverrides"]["worker"]["thinking"], "low")

    def test_empty_light_model_makes_every_role_inherit(self):
        args = Args()
        args.light = ""
        out = configure_pi.merged({}, args)
        overrides = out["subagents"]["agentOverrides"]
        for role in ("scout", "worker", "reviewer", "oracle"):
            self.assertEqual(overrides[role]["model"], "inherit")
        # A previously configured light model is reset to inherit.
        pinned = configure_pi.merged({}, Args())
        reset = configure_pi.merged(pinned, args)
        self.assertEqual(reset["subagents"]["agentOverrides"]["worker"]["model"], "inherit")

    def test_guard_path_is_listed_once_even_after_repo_moves(self):
        first = configure_pi.merged({}, Args())
        moved = Args()
        moved.repo = "/elsewhere/leve"
        second = configure_pi.merged(first, moved)
        guards = second["subagents"]["defaultSubagentOnlyExtensions"]
        self.assertEqual(guards, ["/elsewhere/leve/extensions/leve-guard/index.js"])

    def test_subagent_limits_are_written(self):
        cfg = configure_pi.merged_subagent_config({"other": 1})
        self.assertEqual(cfg["maxSubagentDepth"], 1)
        self.assertEqual(cfg["timeoutMs"], 900000)
        self.assertEqual(cfg["globalConcurrencyLimit"], 1)
        self.assertEqual(cfg["other"], 1)
        parallel = configure_pi.merged_subagent_config({}, timeout_ms=120000, concurrency=4)
        self.assertEqual(parallel["timeoutMs"], 120000)
        self.assertEqual(parallel["globalConcurrencyLimit"], 4)


class ProjectPolicyTests(unittest.TestCase):
    template = "## Policy\n- rule one\n"

    def test_adds_block_to_empty_and_existing_files(self):
        self.assertIn(project_policy.BEGIN, project_policy.apply("", self.template))
        text = project_policy.apply("# My project\n\nKeep this.\n", self.template)
        self.assertTrue(text.startswith("# My project"))
        self.assertIn("rule one", text)

    def test_refresh_replaces_block_and_keeps_surrounding_text(self):
        first = project_policy.apply("# Mine\n", self.template)
        edited = first.replace("rule one", "old rule")
        refreshed = project_policy.apply(edited + "\n## Mine again\n", self.template)
        self.assertEqual(refreshed.count(project_policy.BEGIN), 1)
        self.assertIn("rule one", refreshed)
        self.assertNotIn("old rule", refreshed)
        self.assertIn("## Mine again", refreshed)


class EnvFileTests(unittest.TestCase):
    def test_parses_quotes_comments_and_blank_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "leve.env"
            path.write_text('# comment\n\nA=1\nB="two words"\nC=\'x\'\n', encoding="utf-8")
            self.assertEqual(leveconfig.parse_env_file(path), {"A": "1", "B": "two words", "C": "x"})

    def test_light_model_helper_and_defaults(self):
        config = dict(leveconfig.DEFAULTS)
        self.assertEqual(leveconfig.light_model(config), "")
        config["LEVE_LIGHT_MODEL"] = "  splash/local/qwen4  "
        self.assertEqual(leveconfig.light_model(config), "splash/local/qwen4")
        self.assertNotIn("LEVE_BACKEND", leveconfig.DEFAULTS)
        self.assertNotIn("LEVE_DEEP_MODEL", leveconfig.DEFAULTS)

    def test_environment_overrides_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "config").mkdir()
            (Path(tmp) / "config" / "leve.env").write_text("LEVE_SUBAGENT_CONCURRENCY=2\n", encoding="utf-8")
            os.environ["LEVE_SUBAGENT_CONCURRENCY"] = "4"
            try:
                self.assertEqual(leveconfig.load(Path(tmp))["LEVE_SUBAGENT_CONCURRENCY"], "4")
            finally:
                del os.environ["LEVE_SUBAGENT_CONCURRENCY"]


if __name__ == "__main__":
    unittest.main()
