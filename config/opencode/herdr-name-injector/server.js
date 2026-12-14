// Injects this pane's Herdr agent name into the assembled request before every
// model call ("context" hook), so the name is present already in the first
// prompt. The tui.js instructions entry is the fallback for sessions the
// server cannot resolve: an entry put while a step is in flight is only
// rendered from the next step boundary, so it can never cover the first
// model call. Where this hook resolves the pane it owns the channel instead:
// it pushes the intro into the outgoing request and removes any matching
// entry, so the model never sees the intro twice.
//
// The server process env cannot identify the calling pane: a shared server is
// spawned once by whichever pane started it first, so its HERDR_PANE_ID is
// stale. Instead, the session -> pane mapping reported to Herdr by the TUI is
// resolved through `herdr agent list`, and whoami runs with an explicit
// HERDR_PANE_ID override. Subagent sessions are never reported to Herdr, so
// they match nothing and stay unnamed.
//
// Rex receives no opencode session reports, so in Rex tui.js writes the block
// id to REX_SESSIONS/<sessionID>, and whoami runs with a REX_BLOCK override.
// Neither check reads this server's env, which is stale. Herdr is asked first,
// so a session listed there resolves through Herdr even if a Rex mapping exists.

import { execFile } from "node:child_process";
import { existsSync } from "node:fs";
import { readFile } from "node:fs/promises";
import { delimiter, dirname, join } from "node:path";
import { promisify } from "node:util";

const execFileAsync = promisify(execFile);
const HOME = process.env.HOME;
const MUXES = {
  herdr: { whoami: `${HOME}/dotfiles/config/herdr/local-plugins/agent-names/bin/whoami`, env: "HERDR_PANE_ID", timeout: 2_000 },
  rex: { whoami: `${HOME}/dotfiles/config/rex/local-plugins/agent-names/bin/whoami`, env: "REX_BLOCK", timeout: 5_000 },
};
// Written by tui.js; keep the path in sync with REX_SESSIONS there.
const REX_SESSIONS = `${process.env.XDG_STATE_HOME || `${HOME}/.local/state`}/rex-plugins/agent-names/opencode-sessions`;
const HERDR =
  process.env.HERDR_BIN_PATH ||
  (process.env.PATH ?? "").split(delimiter).map((dir) => join(dir, "herdr")).find((bin) => existsSync(bin));
const KEY = "herdr-agent-name";
const INTRO_TTL_MS = 30_000; // rerolled names are picked up within this window
const MISS_TTL_MS = 5_000; // a not-yet-reported session is retried after this
const POLL_MS = 3_000; // the TUI reports its session around admission; the first
const POLL_STEP_MS = 250; // model call can win that race, so poll briefly once

const metas = new Map(); // sessionID -> isRootSession
const intros = new Map(); // "mux:id" -> { value: string | undefined, at: number }
const targets = new Map(); // sessionID -> { target: { mux, id } | undefined, at: number }

// Subagent sessions are never reported, so only root sessions resolve.
async function isRootSession(ctx, sessionID) {
  let root = metas.get(sessionID);
  if (root === undefined) {
    const session = await ctx.session.get({ sessionID }).catch(() => undefined);
    root = !session?.parentID;
    if (metas.size > 500) metas.clear();
    metas.set(sessionID, root);
  }
  return root;
}

async function lookupPane(sessionID) {
  if (!HERDR) return undefined;
  try {
    const { stdout } = await execFileAsync(HERDR, ["agent", "list"], { timeout: 2_000 });
    const agents = JSON.parse(stdout)?.result?.agents ?? [];
    return agents.find((agent) => agent?.agent_session?.value === sessionID)?.pane_id;
  } catch {
    return undefined;
  }
}

async function lookupTarget(sessionID) {
  const pane = await lookupPane(sessionID);
  if (pane) return { mux: "herdr", id: pane };
  const block = await readFile(join(REX_SESSIONS, sessionID), "utf8").catch(() => "");
  return block.trim() ? { mux: "rex", id: block.trim() } : undefined;
}

async function targetForSession(sessionID) {
  const hit = targets.get(sessionID);
  if (hit?.target) return hit.target;
  if (hit && Date.now() - hit.at < MISS_TTL_MS) return undefined;
  const deadline = hit ? Date.now() : Date.now() + POLL_MS; // poll only on first miss
  let target;
  do {
    target = await lookupTarget(sessionID);
    if (target || Date.now() >= deadline) break;
    await new Promise((resolve) => setTimeout(resolve, POLL_STEP_MS));
  } while (true);
  if (targets.size > 500) targets.clear();
  targets.set(sessionID, { target, at: Date.now() });
  return target;
}

async function introduction({ mux, id }) {
  const key = `${mux}:${id}`;
  const hit = intros.get(key);
  if (hit && Date.now() - hit.at < INTRO_TTL_MS) return hit.value;
  const { whoami, env, timeout } = MUXES[mux];
  let value;
  try {
    const { stdout } = await execFileAsync(whoami, [], { timeout, env: { ...process.env, [env]: id } });
    value = stdout.trim() || undefined;
  } catch {
    value = hit?.value; // keep the last good intro on transient failures
  }
  intros.set(key, { value, at: Date.now() });
  return value;
}

export default {
  id: "herdr.name-injector",
  async setup(ctx) {
    // The parent dir exists once Rex agent-names has run, before any TUI records.
    if (!HERDR && !existsSync(dirname(REX_SESSIONS))) return;
    const registration = await ctx.session.hook("context", async (event) => {
      if (!(await isRootSession(ctx, event.sessionID))) return;
      const target = await targetForSession(event.sessionID);
      const intro = target ? await introduction(target) : undefined;
      if (!intro) return;
      // An existing entry from the TUI fallback is not rendered for the
      // in-flight step anyway; remove it so later steps don't render it twice.
      const entries = await ctx.session.instructions.entry
        .list({ sessionID: event.sessionID })
        .catch(() => undefined);
      if (entries?.some?.((entry) => entry?.key === KEY)) {
        await ctx.session.instructions.entry
          .remove({ sessionID: event.sessionID, key: KEY })
          .catch(() => {});
      }
      event.system.push({ type: "text", text: intro });
    });
    return () => registration.dispose();
  },
  // V1 calls server() and ignores setup(); the hook this plugin needs is V2-only.
  async server() {
    return {};
  },
};
