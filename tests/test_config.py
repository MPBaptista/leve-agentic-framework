"""Tests for the configuration helpers. Run: python3 -m unittest discover -s tests -p 'test_*.py'"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
import configure_pi  # noqa: E402
import leveconfig  # noqa: E402
import project_policy  # noqa: E402


class Args:
    provider = "llama.cpp"
    light = "Ornith-1.5-9B-Q8_0"
    repo = "/opt/leve"


class ConfigurePiTests(unittest.TestCase):
    def test_sets_models_and_tools_per_role(self):
        out = configure_pi.merged({}, Args())
        overrides = out["subagents"]["agentOverrides"]
        self.assertEqual(overrides["worker"]["model"], "llama.cpp/Ornith-1.5-9B-Q8_0")
        self.assertEqual(overrides["scout"]["model"], "llama.cpp/Ornith-1.5-9B-Q8_0")
        self.assertEqual(overrides["reviewer"]["model"], "inherit")
        self.assertEqual(overrides["oracle"]["model"], "inherit")
        self.assertIsInstance(overrides["worker"]["tools"], list)
        self.assertIn("edit", overrides["worker"]["tools"])
        for read_only in ("scout", "reviewer", "oracle"):
            self.assertNotIn("edit", overrides[read_only]["tools"])
            self.assertNotIn("bash", overrides[read_only]["tools"])

    def test_is_idempotent_and_keeps_unrelated_keys(self):
        base = {"defaultModel": "gemma", "subagents": {"agentOverrides": {"worker": {"thinking": "low"}}}}
        once = configure_pi.merged(base, Args())
        twice = configure_pi.merged(once, Args())
        self.assertEqual(once, twice)
        self.assertEqual(once["defaultModel"], "gemma")
        self.assertEqual(once["subagents"]["agentOverrides"]["worker"]["thinking"], "low")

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
        self.assertEqual(cfg["other"], 1)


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

    def test_environment_overrides_file(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "config").mkdir()
            (Path(tmp) / "config" / "leve.env").write_text("LEVE_PORT=9000\n", encoding="utf-8")
            os.environ["LEVE_PORT"] = "9100"
            try:
                self.assertEqual(leveconfig.load(Path(tmp))["LEVE_PORT"], "9100")
            finally:
                del os.environ["LEVE_PORT"]


if __name__ == "__main__":
    unittest.main()
