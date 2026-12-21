/**
 * leve-guard: deterministic guardrails for Pi tool calls.
 *
 * The rules are enforced by code before a tool runs, so they do not depend on
 * the model remembering a prompt. Every decision is appended to
 * `<workspace>/.leve/trace.jsonl`.
 *
 *   bash        blocks broad destructive commands, history-rewriting git,
 *               process killers, privilege escalation, and pipe-to-shell.
 *               Redirects and `tee` may not write protected paths (.git, .env,
 *               keys, credentials, the approval marker). Network tools are
 *               allowed (needed for installs and remote services).
 *   write/edit  blocks paths outside the workspace (after resolving symlinks),
 *               and protected paths. Matching is case-insensitive.
 *   read        blocks secret-looking files (including through symlinks).
 *   plan gate   in a project whose AGENTS.md carries the leve policy block, file
 *               changes are blocked, and shell commands are limited to a
 *               read-only allowlist, until the user runs /leve-approve. Only the
 *               user's command writes the approval marker.
 *
 * There is no tool-call budget: the guard never cuts a session off by call count.
 *
 * This is a set of rules and a gate, not a security boundary. A model that is
 * trying to get around them can usually find a way, for example through a
 * script it writes. Run Pi in a container or VM for real isolation (see
 * docs/ARCHITECTURE.md).
 */
import { appendFileSync, existsSync, mkdirSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { basename, dirname, isAbsolute, join, relative, resolve, sep } from "node:path";

/**
 * Command separators in a shell line: pipes, lists, background, and newlines.
 * A single "&" is a separator unless it belongs to a redirect (">&" or "&>").
 */
const SEPARATORS = /\|\||&&|[|;\n\r]|(?<![>&])&(?![>&])/;

/** Destructive shell patterns. Each one carries the reason shown to the model. */
export const DESTRUCTIVE_BASH = [
  {
    // Targets: root, home, the workspace itself, and any glob that matches all of it (*, .*, ./*, ./.*).
    pattern: /\brm\s+(-[a-zA-Z]*[rR][a-zA-Z]*|--recursive)\b[^\n\r;|&]*\s(\/|~\/?|\$HOME\/?|\.{1,2}\/?|\.?\/?\*|\.\*|\.\/\.\*)(?=\s|$|[;&|\n\r])/,
    reason: "recursive delete of a broad target (/, ~, the workspace, or a glob that matches all of it)",
  },
  { pattern: /\bfind\b[^\n\r|;&]*\s-delete\b/, reason: "find -delete" },
  {
    // Bulk deletion through find/xargs or a {} placeholder: the same risk as rm -rf.
    pattern: /-exec\s+(\S*\/)?rm\b|\bxargs\b[^\n\r]*\brm\b|\brm\b[^\n\r]*\{\}/,
    reason: "bulk deletion through find -exec or xargs",
  },
  {
    // Deleting from an interpreter one-liner bypasses the rm rules.
    pattern: /\b(shutil\.rmtree|os\.remove|os\.unlink|os\.rmdir|fs\.rmSync|fs\.rmdirSync|fs\.unlinkSync)\b/,
    reason: "file deletion through an interpreter one-liner",
  },
  { pattern: /\b(mkfs|shred|diskutil\s+erase\w*)\b|\bdd\s+if=/, reason: "disk or filesystem destruction" },
  { pattern: /(^|[;&|\n\r]\s*)sudo\b/, reason: "privilege escalation (sudo)" },
  {
    // Matches "git push --force", "git -C repo push -f", and similar global options.
    pattern: /\bgit\b(?:\s+-[^\s]+(?:\s+[^\s-][^\s]*)?)*\s+(push\b[^\n\r;|&]*(--force|\s-f\b)|reset\s+--hard\b|clean\s+-[a-zA-Z]*[fd])/,
    reason: "history-rewriting or work-discarding git command",
  },
  { pattern: /\b(pkill|killall)\b|\bkill\s+-9\b/, reason: "killing processes (may stop other services)" },
  { pattern: /\b(shutdown|reboot|halt)\b/, reason: "system power command" },
  { pattern: /\b(curl|wget)\b[^\n\r|]*\|\s*(sh|bash|zsh)\b/, reason: "piping a download into a shell" },
];

/** A shell redirect that writes a file: ">", ">>", "&>". Not "2>&1", ">&1", or "> /dev/null". */
export const REDIRECT_WRITE = /(^|[^0-9])>{1,2}(?!&\d)(?!\s*\/dev\/null)/;

/** Commands that only read. While the plan gate is closed, every shell segment must start with one. */
export const READ_ONLY_COMMANDS = new Set([
  "ls", "cat", "head", "tail", "wc", "grep", "rg", "find", "pwd", "echo", "printf", "which",
  "file", "stat", "tree", "sort", "uniq", "cut", "diff", "git", "basename", "dirname", "test", "true", "false",
]);
const GIT_READ_ONLY = new Set(["status", "diff", "log", "show", "rev-parse", "ls-files"]);

/** Secret-looking paths (posix, relative to the workspace). Case-insensitive; blocked for reads and writes. */
export const SECRET_PATHS = [
  /(^|\/)\.env(\..*)?$/i,
  /\.(pem|key|p12)$/i,
  /(^|\/)id_(rsa|ed25519|ecdsa)(\.pub)?$/i,
  /(^|\/)\.(ssh|aws|gnupg)(\/|$)/i,
];

/** The approval marker. Only the user's /leve-approve command may create it. */
export const APPROVAL_MARKER = ".leve/approved";
const POLICY_MARKER = "leve:begin";

/** Paths the model may not write: version control, secrets, and the approval marker. Case-insensitive. */
export const PROTECTED_PATHS = [/(^|\/)\.git(\/|$)/i, /(^|\/)\.leve\/approved$/i, ...SECRET_PATHS];

/**
 * Find the nearest directory at or above `start` whose AGENTS.md carries the leve policy block.
 * Returns that directory, or null when the project has not opted in.
 */
export function findPolicyRoot(start) {
  let dir = resolve(start);
  for (;;) {
    try {
      if (readFileSync(join(dir, "AGENTS.md"), "utf-8").includes(POLICY_MARKER)) return dir;
    } catch {
      // no AGENTS.md here; keep looking upwards
    }
    const parent = dirname(dir);
    if (parent === dir) return null;
    dir = parent;
  }
}

/**
 * Plan-gate state for a working directory.
 * active: the project opted in. root: the project directory that holds the policy.
 * approved: the user ran /leve-approve (the marker exists in that root).
 */
export function gateState(cwd) {
  const root = findPolicyRoot(cwd);
  if (!root) return { active: false, approved: false, root: null };
  return { active: true, approved: existsSync(join(root, APPROVAL_MARKER)), root };
}

/** True when a shell command only reads: every segment starts with an allowlisted command. */
export function isReadOnlyShell(command) {
  if (/\$\(|`/.test(command)) return false; // command substitution can run anything
  for (const segment of command.split(SEPARATORS)) {
    const tokens = segment.trim().split(/\s+/).filter(Boolean);
    while (tokens.length && /^[A-Za-z_][A-Za-z0-9_]*=/.test(tokens[0])) tokens.shift(); // VAR=value cmd
    if (tokens.length === 0) continue;
    const [cmd, sub] = tokens;
    if (!READ_ONLY_COMMANDS.has(cmd)) return false;
    if (cmd === "git" && !GIT_READ_ONLY.has(sub)) return false;
    if (cmd === "find" && tokens.some((t) => /^-(exec|execdir|ok|okdir|delete|fprint\w*|fls)$/.test(t))) return false;
    if (cmd === "sort" && tokens.some((t) => t === "-o" || t.startsWith("--output"))) return false;
  }
  return true;
}

/** File targets of shell write redirections ("echo x > file", ">> file", "&> file"). */
export function redirectTargets(command) {
  const targets = [];
  const re = /(?:^|[^<>&\d])(?:&>>?|\d?>>?|>&)\s*([^\s;&|<>]+)/g;
  let match;
  while ((match = re.exec(command))) {
    const target = match[1];
    if (/^\d+$/.test(target)) continue; // fd duplication (2>&1)
    if (target === "/dev/null") continue;
    targets.push(target);
  }
  return targets;
}

/** Files that a `tee` invocation would write. */
function teeTargets(command) {
  const targets = [];
  for (const match of command.matchAll(/\btee\b([^\n\r;|&]*)/g)) {
    for (const token of match[1].trim().split(/\s+/).filter(Boolean)) {
      if (!token.startsWith("-")) targets.push(token);
    }
  }
  return targets;
}

/**
 * Decide whether one tool call may run.
 * @param {{toolName: string, input?: any}} event
 * @param {{root: string, gate?: {active: boolean, approved: boolean}}} ctx
 * @returns {{block: boolean, reason?: string}}
 */
export function judge(event, { root, gate = { active: false, approved: false } }) {
  const input = event.input ?? {};
  const planClosed = gate.active && !gate.approved;
  const planNotice = "blocked by leve-guard: the plan is not approved. Present the plan and wait for the user to run /leve-approve";

  if (event.toolName === "bash") {
    const command = String(input.command ?? "");
    if (/\.leve\/approved/i.test(command)) {
      return block("blocked by leve-guard: the approval marker is managed by /leve-approve only");
    }
    for (const rule of DESTRUCTIVE_BASH) {
      if (rule.pattern.test(command)) return block(`blocked by leve-guard: ${rule.reason}`);
    }
    for (const target of [...redirectTargets(command), ...teeTargets(command)]) {
      const abs = resolve(root, target);
      if (isProtected(relPosix(root, abs), PROTECTED_PATHS)) {
        return block("blocked by leve-guard: shell write to a protected path (version control, secrets, or the approval marker)");
      }
    }
    if (planClosed && (REDIRECT_WRITE.test(command) || !isReadOnlyShell(command))) {
      return block(planNotice);
    }
    return allow();
  }

  if (event.toolName === "write" || event.toolName === "edit") {
    const target = resolveInside(root, input.path);
    if (!target) return block("blocked by leve-guard: path is outside the workspace");
    const contained = containment(root, target);
    if (!contained.inside) return block("blocked by leve-guard: path resolves outside the workspace (symlink)");
    if (isProtected(relPosix(root, target), PROTECTED_PATHS) || isProtected(contained.realRel, PROTECTED_PATHS)) {
      return block("blocked by leve-guard: protected path (version control, secrets, or the approval marker)");
    }
    if (planClosed) return block(planNotice);
    return allow();
  }

  if (event.toolName === "read") {
    const target = resolveInside(root, input.path, true);
    if (target) {
      const contained = containment(root, target);
      if (isProtected(relPosix(root, target), SECRET_PATHS) || isProtected(contained.realRel, SECRET_PATHS)) {
        return block("blocked by leve-guard: secret-looking file");
      }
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

/** Resolve a tool path against the workspace, lexically. Returns null when it escapes. */
function resolveInside(root, rawPath, allowOutside = false) {
  if (typeof rawPath !== "string" || rawPath.length === 0) return allowOutside ? root : null;
  const target = resolve(root, rawPath);
  if (allowOutside) return target;
  const rel = relative(root, target);
  if (rel === "") return target;
  if (isAbsolute(rel) || rel.split(sep)[0] === "..") return null;
  return target;
}

/**
 * Check containment after resolving symlinks. The deepest existing ancestor of the
 * target is resolved with realpath, so a symlink inside the workspace that points
 * outside it is caught. Returns the real path relative to the real root.
 */
function containment(root, target) {
  const realRoot = realizePath(root);
  const real = realizePath(target);
  const rel = relative(realRoot, real);
  const inside = rel === "" || (!isAbsolute(rel) && rel.split(sep)[0] !== "..");
  return { inside, realRel: rel.split(sep).join("/") };
}

/**
 * Resolve symlinks in the deepest existing ancestor of `path`, then re-attach the
 * missing tail. Applied the same way to the root and the target, so that /tmp and
 * /private/tmp (and any other link) compare equal.
 */
function realizePath(path) {
  const absolute = resolve(path);
  let existing = absolute;
  const rest = [];
  while (!existsSync(existing)) {
    const parent = dirname(existing);
    if (parent === existing) break;
    rest.unshift(basename(existing));
    existing = parent;
  }
  let real = existing;
  try {
    real = realpathSync(existing);
  } catch {
    // keep the lexical path
  }
  return join(real, ...rest);
}

function relPosix(root, target) {
  return relative(root, target).split(sep).join("/");
}

function isProtected(relPath, patterns) {
  return patterns.some((re) => re.test(relPath));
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
  let count = 0;

  pi.on("tool_call", async (event, ctx) => {
    count += 1;
    const root = resolve(ctx?.cwd ?? process.cwd());
    const verdict = judge(event, { root, gate: gateState(root) });
    trace(root, {
      ts: new Date().toISOString(),
      n: count,
      tool: event.toolName,
      toolCallId: event.toolCallId,
      decision: verdict.block ? "block" : "allow",
      reason: verdict.reason ?? null,
    });
    if (verdict.block) {
      return { block: true, reason: verdict.reason };
    }
    return undefined;
  });

  // Slash commands are typed by the user; the model cannot run them.
  pi.registerCommand("leve-approve", {
    description: "Approve the plan in this project so the orchestrator may change files",
    handler: async (_args, ctx) => {
      const cwd = resolve(ctx?.cwd ?? process.cwd());
      const gate = gateState(cwd);
      const root = gate.root ?? cwd;
      mkdirSync(join(root, ".leve"), { recursive: true });
      writeFileSync(join(root, APPROVAL_MARKER), JSON.stringify({ approved_at: new Date().toISOString() }) + "\n");
      trace(root, { ts: new Date().toISOString(), event: "plan-approved" });
      const note = gate.active ? "" : " (No leve policy block found above this folder, so the gate is not active here.)";
      ctx?.ui?.notify?.("Plan approved. The orchestrator may now change files in this project." + note, "info");
    },
  });

  pi.registerCommand("leve-revoke", {
    description: "Close the plan gate again in this project",
    handler: async (_args, ctx) => {
      const cwd = resolve(ctx?.cwd ?? process.cwd());
      const root = gateState(cwd).root ?? cwd;
      rmSync(join(root, APPROVAL_MARKER), { force: true });
      trace(root, { ts: new Date().toISOString(), event: "plan-revoked" });
      ctx?.ui?.notify?.("Plan gate closed. File changes need approval again.", "info");
    },
  });
}
