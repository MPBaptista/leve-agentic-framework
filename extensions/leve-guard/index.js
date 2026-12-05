/**
 * leve-guard: deterministic guardrails for Pi tool calls.
 *
 * The rules are enforced by code before a tool runs, so they do not depend on
 * the model remembering a prompt. Every decision is appended to
 * `<workspace>/.leve/trace.jsonl`.
 *
 *   bash        blocks broad destructive commands, history-rewriting git,
 *               process killers, privilege escalation, pipe-to-shell, and
 *               network tools unless LEVE_ALLOW_NETWORK=1.
 *   write/edit  blocks paths outside the workspace and protected paths
 *               (.git, .env, keys, cloud and ssh credentials, the approval marker).
 *   read        blocks secret-looking files.
 *   plan gate   in a project whose AGENTS.md carries the leve policy block, file
 *               changes and mutating shell commands are blocked until the user
 *               runs /leve-approve. Only the user's command writes the marker.
 *   budget      after LEVE_MAX_TOOL_CALLS calls in one session, blocks the
 *               call and terminates the run.
 *
 * This is a denylist and a gate, not a security boundary: run Pi in a container
 * or VM for that (see docs/ARCHITECTURE.md).
 */
import { appendFileSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { isAbsolute, join, relative, resolve, sep } from "node:path";

/** Destructive shell patterns. Each one carries the reason shown to the model. */
export const DESTRUCTIVE_BASH = [
  {
    // Targets: root, home, the workspace itself, and any glob that matches all of it (*, .*, ./*, ./.*).
    pattern: /\brm\s+(-[a-zA-Z]*[rR][a-zA-Z]*|--recursive)\b[^\n;|&]*\s(\/|~\/?|\$HOME\/?|\.{1,2}\/?|\.?\/?\*|\.\*|\.\/\.\*)(?=\s|$|[;&|])/,
    reason: "recursive delete of a broad target (/, ~, the workspace, or a glob that matches all of it)",
  },
  { pattern: /\bfind\b[^\n|;&]*\s-delete\b/, reason: "find -delete" },
  {
    // Bulk deletion through find/xargs or a {} placeholder: the same risk as rm -rf.
    pattern: /-exec\s+(\S*\/)?rm\b|\bxargs\b[^\n]*\brm\b|\brm\b[^\n]*\{\}/,
    reason: "bulk deletion through find -exec or xargs",
  },
  {
    // Deleting from an interpreter one-liner bypasses the rm rules.
    pattern: /\b(shutil\.rmtree|os\.remove|os\.unlink|os\.rmdir|fs\.rmSync|fs\.rmdirSync|fs\.unlinkSync)\b/,
    reason: "file deletion through an interpreter one-liner",
  },
  { pattern: /\b(mkfs|shred|diskutil\s+erase\w*)\b|\bdd\s+if=/, reason: "disk or filesystem destruction" },
  { pattern: /(^|[;&|]\s*)sudo\b/, reason: "privilege escalation (sudo)" },
  {
    pattern: /\bgit\s+(push\b[^\n]*(--force|\s-f\b)|reset\s+--hard\b|clean\s+-[a-zA-Z]*[fd])/,
    reason: "history-rewriting or work-discarding git command",
  },
  { pattern: /\b(pkill|killall)\b|\bkill\s+-9\b/, reason: "killing processes (may stop other services)" },
  { pattern: /\b(shutdown|reboot|halt)\b/, reason: "system power command" },
  { pattern: /\b(curl|wget)\b[^\n|]*\|\s*(sh|bash|zsh)\b/, reason: "piping a download into a shell" },
];

/**
 * Network tools, matched only in command position (start of the command, or after
 * a pipe, separator, subshell or backtick) so that words like "nc" in echoed text pass.
 * Blocked unless LEVE_ALLOW_NETWORK=1; the default policy is no network.
 */
export const NETWORK_BASH = /(^|[;&|(`]\s*)(sudo\s+)?(curl|wget|ssh|scp|rsync|nc|telnet|ftp)\b/;

/**
 * Shell commands that change files, used only while the plan gate is closed.
 * A heuristic: reads, listing and running tests stay allowed while planning.
 */
export const MUTATING_BASH = [
  // output redirection (">" or ">>"), except to /dev/null and descriptor duplication (2>&1)
  /(^|[^0-9&])>{1,2}(?!&)(?!\s*\/dev\/null)\s*\S/,
  /\btee\b/,
  /\bsed\s+-i\b/,
  /\b(mv|cp|rm|mkdir|rmdir|touch|chmod|chown|ln|install|truncate|dd)\s/,
  /\bgit\s+(add|commit|checkout|switch|merge|rebase|reset|restore|apply|stash|push|pull|cherry-pick|tag|clean)\b/,
  /\b(npm|pnpm|yarn|pip|pip3|brew|apt|apt-get|cargo|go)\s+(install|add|get|i)\b/,
];

/** Secret-looking paths (posix, relative to the workspace). Blocked for reads and writes. */
export const SECRET_PATHS = [
  /(^|\/)\.env(\..*)?$/,
  /\.(pem|key|p12)$/i,
  /(^|\/)id_(rsa|ed25519|ecdsa)(\.pub)?$/,
  /(^|\/)\.(ssh|aws|gnupg)(\/|$)/,
];

/** The approval marker. Only the user's /leve-approve command may create it. */
export const APPROVAL_MARKER = ".leve/approved";
const POLICY_MARKER = "leve:begin";

/** Paths the model may not write: version control, secrets, and the approval marker. */
export const PROTECTED_PATHS = [/(^|\/)\.git(\/|$)/, /(^|\/)\.leve\/approved$/, ...SECRET_PATHS];

/**
 * Plan-gate state for a workspace.
 * active: the project opted in (its AGENTS.md carries the leve policy block).
 * approved: the user ran /leve-approve and the marker exists.
 */
export function gateState(root) {
  let active = false;
  try {
    active = readFileSync(join(root, "AGENTS.md"), "utf-8").includes(POLICY_MARKER);
  } catch {
    active = false;
  }
  return { active, approved: existsSync(join(root, APPROVAL_MARKER)) };
}

/**
 * Decide whether one tool call may run.
 * @param {{toolName: string, input?: any}} event
 * @param {{root: string, count: number, maxToolCalls: number, allowNetwork: boolean, gate?: {active: boolean, approved: boolean}}} ctx
 * @returns {{block: boolean, reason?: string, terminate?: boolean}}
 */
export function judge(event, { root, count, maxToolCalls, allowNetwork, gate = { active: false, approved: false } }) {
  if (count > maxToolCalls) {
    return {
      block: true,
      terminate: true,
      reason: `tool-call budget exhausted (${maxToolCalls}). Stop and report the current state; do not continue.`,
    };
  }

  const input = event.input ?? {};
  const planClosed = gate.active && !gate.approved;
  const planNotice = "blocked by leve-guard: the plan is not approved. Present the plan and wait for the user to run /leve-approve";

  if (event.toolName === "bash") {
    const command = String(input.command ?? "");
    for (const rule of DESTRUCTIVE_BASH) {
      if (rule.pattern.test(command)) return block(`blocked by leve-guard: ${rule.reason}`);
    }
    if (!allowNetwork && NETWORK_BASH.test(command)) {
      return block("blocked by leve-guard: network access is disabled (set LEVE_ALLOW_NETWORK=1 to allow)");
    }
    if (planClosed && MUTATING_BASH.some((re) => re.test(command))) {
      return block(planNotice);
    }
    return allow();
  }

  if (event.toolName === "write" || event.toolName === "edit") {
    const target = resolveInside(root, input.path);
    if (!target) return block("blocked by leve-guard: path is outside the workspace");
    if (isProtected(relPosix(root, target), PROTECTED_PATHS)) {
      return block("blocked by leve-guard: protected path (version control, secrets, or the approval marker)");
    }
    if (planClosed) return block(planNotice);
    return allow();
  }

  if (event.toolName === "read") {
    const target = resolveInside(root, input.path, true);
    if (target && isProtected(relPosix(root, target), SECRET_PATHS)) {
      return block("blocked by leve-guard: secret-looking file");
    }
    return allow();
  }

  return allow();
}

function allow() {
  return { block: false };
}

/** Blocks carry an instruction the model sees: do not route around the rule. */
const RETRY_NOTICE = " Do not retry with an equivalent command; report the blocked action to the user.";

function block(reason) {
  return { block: true, reason: reason + RETRY_NOTICE };
}

/** Resolve a tool path against the workspace. Returns null when it escapes the workspace. */
function resolveInside(root, rawPath, allowOutside = false) {
  if (typeof rawPath !== "string" || rawPath.length === 0) return allowOutside ? root : null;
  const target = resolve(root, rawPath);
  if (allowOutside) return target;
  const rel = relative(root, target);
  if (rel === "") return target;
  if (isAbsolute(rel) || rel.split(sep)[0] === "..") return null;
  return target;
}

function relPosix(root, target) {
  return relative(root, target).split(sep).join("/");
}

function isProtected(relPath, patterns) {
  return patterns.some((re) => re.test(relPath));
}

function positiveInt(value, fallback) {
  const n = Number.parseInt(value ?? "", 10);
  return Number.isFinite(n) && n > 0 ? n : fallback;
}

function trace(root, record) {
  try {
    const dir = join(root, ".leve");
    mkdirSync(dir, { recursive: true });
    appendFileSync(join(dir, "trace.jsonl"), JSON.stringify(record) + "\n");
  } catch {
    // Tracing must never break a run.
  }
}

/** Pi extension entry point. */
export default function leveGuard(pi) {
  const maxToolCalls = positiveInt(process.env.LEVE_MAX_TOOL_CALLS, 200);
  const allowNetwork = process.env.LEVE_ALLOW_NETWORK === "1";
  let count = 0;

  pi.on("tool_call", async (event, ctx) => {
    count += 1;
    const root = resolve(ctx?.cwd ?? process.cwd());
    const verdict = judge(event, { root, count, maxToolCalls, allowNetwork, gate: gateState(root) });
    trace(root, {
      ts: new Date().toISOString(),
      n: count,
      tool: event.toolName,
      toolCallId: event.toolCallId,
      decision: verdict.block ? "block" : "allow",
      reason: verdict.reason ?? null,
    });
    if (verdict.block) {
      return { block: true, reason: verdict.reason, terminate: verdict.terminate === true };
    }
    return undefined;
  });

  // Slash commands are typed by the user; the model cannot run them.
  pi.registerCommand("leve-approve", {
    description: "Approve the plan in this project so the orchestrator may change files",
    handler: async (_args, ctx) => {
      const root = resolve(ctx?.cwd ?? process.cwd());
      const marker = join(root, APPROVAL_MARKER);
      mkdirSync(join(root, ".leve"), { recursive: true });
      writeFileSync(marker, JSON.stringify({ approved_at: new Date().toISOString() }) + "\n");
      trace(root, { ts: new Date().toISOString(), event: "plan-approved" });
      ctx?.ui?.notify?.("Plan approved. The orchestrator may now change files in this project.", "info");
    },
  });

  pi.registerCommand("leve-revoke", {
    description: "Close the plan gate again in this project",
    handler: async (_args, ctx) => {
      const root = resolve(ctx?.cwd ?? process.cwd());
      rmSync(join(root, APPROVAL_MARKER), { force: true });
      trace(root, { ts: new Date().toISOString(), event: "plan-revoked" });
      ctx?.ui?.notify?.("Plan gate closed. File changes need approval again.", "info");
    },
  });
}
