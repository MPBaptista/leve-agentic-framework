// Workflow: fix-and-test (pi-subagents workflow script, statement body).
//
// Runs a worker until a host-run check passes, with at most two retries.
// The check is executed by the host (the subagent `gate` option), so success is
// decided by the command's exit status, not by the worker's report.
//
// Run from Pi:
//   subagent({ workflow: "./workflows/fix-and-test.js",
//              args: { task: "Fix the failing add() in calc.py", gate: "python3 -m unittest -q" } })
// Check the script first with:
//   subagent({ action: "validate", workflow: "./workflows/fix-and-test.js" })
//
// Inputs (args): task (string, required), gate (string, required: the verification command).

const MAX_ATTEMPTS = 3; // one attempt plus two retries
const task = String((args && args.task) || "").trim();
const gate = String((args && args.gate) || "").trim();

if (!task) throw new Error("args.task is required");
if (!gate) throw new Error("args.gate is required: the command that proves the fix");

const attempts = [];
let feedback = "";

for (let attempt = 1; attempt <= MAX_ATTEMPTS; attempt++) {
  const brief = [
    task,
    `Verification command (the host runs it after you finish): ${gate}`,
    feedback ? `The previous attempt failed verification. Its output:\n${feedback}` : "",
    "Change only what the task needs. Do not edit the verification target to make it pass.",
  ]
    .filter(Boolean)
    .join("\n\n");

  let stage;
  try {
    stage = await runs.run(`fix-attempt-${attempt}`, { agent: "worker", task: brief, gate });
  } catch (error) {
    // A failed gate can surface as a thrown error. Record it the same way as a returned failure.
    stage = { ok: false, output: String((error && error.message) || error) };
  }

  const passed = Boolean(stage && stage.ok !== false);
  attempts.push({
    attempt,
    passed,
    output: String((stage && stage.output) || "").slice(-2000),
  });

  if (passed) {
    return { status: "verified", gate, attempts };
  }
  feedback = String((stage && stage.output) || "").slice(-2000);
}

return { status: "failed", gate, attempts };
