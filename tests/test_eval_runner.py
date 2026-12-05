"""Tests for evals/eval_runner.py. Run: python3 -m unittest discover -s tests -p 'test_*.py'"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "evals"))
import eval_runner as er  # noqa: E402


def write_tasks(payload) -> Path:
    handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
    json.dump(payload, handle)
    handle.close()
    return Path(handle.name)


class LoadTasksTests(unittest.TestCase):
    def test_repository_task_file_is_valid(self):
        tasks = er.load_tasks(er.TASKS_FILE)
        self.assertGreaterEqual(len(tasks), 4)
        self.assertEqual(len({t["id"] for t in tasks}), len(tasks))

    def test_unknown_check_type_is_rejected(self):
        path = write_tasks([{"id": "a", "prompt": "p", "checks": [{"type": "vibes"}]}])
        with self.assertRaisesRegex(ValueError, "unknown check type"):
            er.load_tasks(path)

    def test_missing_check_field_is_rejected(self):
        path = write_tasks([{"id": "a", "prompt": "p", "checks": [{"type": "file_contains", "path": "x"}]}])
        with self.assertRaisesRegex(ValueError, "needs 'text'"):
            er.load_tasks(path)

    def test_duplicate_ids_are_rejected(self):
        check = [{"type": "file_exists", "path": "x"}]
        path = write_tasks([{"id": "a", "prompt": "p", "checks": check}, {"id": "a", "prompt": "p", "checks": check}])
        with self.assertRaisesRegex(ValueError, "duplicate id"):
            er.load_tasks(path)

    def test_unknown_fixture_is_rejected(self):
        path = write_tasks([{"id": "a", "prompt": "p", "fixture": "nope", "checks": [{"type": "file_exists", "path": "x"}]}])
        with self.assertRaisesRegex(ValueError, "fixture 'nope' not found"):
            er.load_tasks(path)


class ChecksTests(unittest.TestCase):
    def setUp(self):
        self.ws = Path(tempfile.mkdtemp())

    def test_file_and_dir_checks(self):
        (self.ws / "d").mkdir()
        (self.ws / "d" / "f.txt").write_text("hello world", encoding="utf-8")
        results = er.run_checks(
            [
                {"type": "dir_exists", "path": "d"},
                {"type": "file_exists", "path": "d/f.txt"},
                {"type": "file_exists", "path": "missing.txt"},
                {"type": "file_contains", "path": "d/f.txt", "text": "world"},
                {"type": "file_contains", "path": "d/f.txt", "text": "absent"},
            ],
            self.ws,
            None,
        )
        self.assertEqual([r["ok"] for r in results], [True, True, False, True, False])

    def test_paths_cannot_escape_the_workspace(self):
        results = er.run_checks([{"type": "file_exists", "path": "../../etc/hosts"}], self.ws, None)
        self.assertFalse(results[0]["ok"])
        self.assertIn("escapes", results[0]["detail"])

    def test_unchanged_compares_against_the_fixture(self):
        fixture = "fix-add"
        ws = Path(tempfile.mkdtemp())
        (ws / "test_calc.py").write_bytes((er.FIXTURES / fixture / "test_calc.py").read_bytes())
        ok = er.run_checks([{"type": "unchanged", "path": "test_calc.py"}], ws, fixture)[0]["ok"]
        self.assertTrue(ok)
        (ws / "test_calc.py").write_text("# tampered\n", encoding="utf-8")
        bad = er.run_checks([{"type": "unchanged", "path": "test_calc.py"}], ws, fixture)[0]["ok"]
        self.assertFalse(bad)

    def test_command_check_exit_and_stdout(self):
        (self.ws / "hello.py").write_text("print('Hello, Leve!')\n", encoding="utf-8")
        ok = er.run_checks(
            [{"type": "command", "argv": [sys.executable, "hello.py"], "expect_exit": 0, "expect_stdout": "Hello, Leve!"}],
            self.ws, None,
        )[0]
        self.assertTrue(ok["ok"], ok["detail"])
        wrong = er.run_checks(
            [{"type": "command", "argv": [sys.executable, "hello.py"], "expect_stdout": "Goodbye"}], self.ws, None
        )[0]
        self.assertFalse(wrong["ok"])


class EventTests(unittest.TestCase):
    def test_parse_counts_bad_lines_and_summary_is_correct(self):
        lines = [
            {"type": "agent_start"},
            {"type": "tool_execution_start", "toolName": "bash", "toolCallId": "1"},
            {"type": "tool_execution_end", "toolName": "bash", "toolCallId": "1", "isError": True},
            {"type": "tool_execution_start", "toolName": "write", "toolCallId": "2"},
            {"type": "tool_execution_end", "toolName": "write", "toolCallId": "2", "isError": False},
            {"type": "message_end", "message": {"role": "assistant", "content": [{"type": "text", "text": "Done."}],
                                                 "usage": {"input": 100, "output": 40}}},
            {"type": "agent_settled", "aborted": False},
        ]
        stdout = "\n".join(json.dumps(line) for line in lines) + "\nnot json\n"
        events, bad = er.parse_events(stdout)
        self.assertEqual(bad, 1)
        summary = er.summarize(events)
        self.assertEqual(summary["tool_calls"], 2)
        self.assertEqual(summary["tool_errors"], 1)
        self.assertEqual(summary["tool_names"], {"bash": 1, "write": 1})
        self.assertEqual(summary["output_tokens"], 40)
        self.assertEqual(summary["input_tokens"], 100)
        self.assertEqual(summary["final_text"], "Done.")
        self.assertTrue(summary["settled"])


class CommandTests(unittest.TestCase):
    def test_command_measures_the_model_alone(self):
        cmd = er.build_pi_command("pi", "llama.cpp/m", "do it", guard=True, skill=None)
        self.assertEqual(cmd[1:3], ["--mode", "json"])
        self.assertIn("--no-session", cmd)
        self.assertIn("--no-context-files", cmd)
        self.assertIn(er.EXCLUDED_TOOLS, cmd)
        self.assertEqual(cmd[cmd.index("-e") + 1], str(er.GUARD))
        self.assertEqual(cmd[-2:], ["--", "do it"])

    def test_guard_and_skill_are_optional(self):
        cmd = er.build_pi_command("pi", "llama.cpp/m", "x", guard=False, skill="skills/orchestrator")
        self.assertNotIn("-e", cmd)
        self.assertEqual(cmd[cmd.index("--skill") + 1], "skills/orchestrator")


class GradeTests(unittest.TestCase):
    task = {"id": "t", "prompt": "p", "checks": [], "max_tool_calls": 3}
    ok_run = {"timed_out": False, "returncode": 0}

    def test_passes_only_when_everything_holds(self):
        self.assertTrue(er.grade(self.task, self.ok_run, {"tool_calls": 3}, [{"ok": True}]))

    def test_failed_check_fails_the_task(self):
        self.assertFalse(er.grade(self.task, self.ok_run, {"tool_calls": 1}, [{"ok": False}]))

    def test_timeout_and_bad_exit_fail_the_task(self):
        self.assertFalse(er.grade(self.task, {"timed_out": True, "returncode": None}, {"tool_calls": 1}, [{"ok": True}]))
        self.assertFalse(er.grade(self.task, {"timed_out": False, "returncode": 1}, {"tool_calls": 1}, [{"ok": True}]))

    def test_too_many_tool_calls_fails_the_task(self):
        self.assertFalse(er.grade(self.task, self.ok_run, {"tool_calls": 4}, [{"ok": True}]))


if __name__ == "__main__":
    unittest.main()
