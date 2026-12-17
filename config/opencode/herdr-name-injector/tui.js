import { Plugin } from "@opencode/plugin/tui";
import { execFile, spawn } from "node:child_process";
import { randomUUID } from "node:crypto";
import { mkdir, readdir, rename, stat, unlink, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { promisify } from "node:util";

const execFileAsync = promisify(execFile);
const HOME = process.env.HOME;
const KEY = "herdr-agent-name";
const injected = new Set();
const recorded = new Set();

// Herdr is the innermost multiplexer when it runs inside a Rex pane, so it wins.
const IN_HERDR = !!(process.env.HERDR_ENV === "1" || process.env.HERDR_PANE_ID || process.env.HERDR_SOCKET_PATH);
const REX_BLOCK = IN_HERDR ? undefined : process.env.REX_BLOCK;
const WHOAMI = REX_BLOCK
  ? `${HOME}/dotfiles/config/rex/local-plugins/agent-names/bin/whoami`
  : `${HOME}/dotfiles/config/herdr/local-plugins/agent-names/bin/whoami`;
// Rex receives no opencode session reports, so the TUI writes the block id to
// REX_SESSIONS/<sessionID> for server.js. Keep the path in sync there.
const REX_SESSIONS = `${process.env.XDG_STATE_HOME || `${HOME}/.local/state`}/rex-plugins/agent-names/opencode-sessions`;
const REX_SESSIONS_TTL_MS = 7 * 24 * 60 * 60 * 1000;

async function pruneRexSessions() {
  const cutoff = Date.now() - REX_SESSIONS_TTL_MS;
  for (const name of await readdir(REX_SESSIONS)) {
    const file = join(REX_SESSIONS, name);
    const { mtimeMs } = await stat(file).catch(() => ({ mtimeMs: Infinity }));
    if (mtimeMs < cutoff) await unlink(file).catch(() => {});
  }
}

async function recordRexSession(sessionID) {
  if (recorded.has(sessionID)) return;
  recorded.add(sessionID);
  await mkdir(REX_SESSIONS, { recursive: true });
  const tmp = join(REX_SESSIONS, `.${sessionID}.${randomUUID()}.tmp`);
  await writeFile(tmp, REX_BLOCK);
  await rename(tmp, join(REX_SESSIONS, sessionID));
  await pruneRexSessions();
}

async function resolveIntroduction() {
  try {
    const { stdout } = await execFileAsync(WHOAMI, ["--wait", "8"], { timeout: 12_000 });
    return stdout.trim() || undefined;
  } catch {
    return undefined;
  }
}

function currentSessionID(context) {
  const route = context.ui.router.current();
  if (!route) return undefined;
  if (route.params?.sessionID) return route.params.sessionID;
  if ((route.name === "session" || route.type === "session") && route.sessionID) return route.sessionID;
  return undefined;
}

function eventSessionID(details) {
  const properties = details?.properties ?? {};
  return properties.sessionID ?? properties.info?.id ?? properties.info?.sessionID;
}

export default Plugin.define({
  id: "herdr.name-injector",
  setup(context) {
    if (!REX_BLOCK && (process.env.HERDR_ENV !== "1" || !process.env.HERDR_PANE_ID)) return;

    async function inject(sessionID) {
      if (!sessionID) return;
      if (REX_BLOCK) await recordRexSession(sessionID).catch(() => recorded.delete(sessionID));
      const value = await resolveIntroduction();
      if (!value) return;
      const name = value.match(/(?:herdr agent name|Rex block label): ([^)]+)/)?.[1] ?? "";
      const marker = `${sessionID}\n${name}`;
      if (injected.has(marker)) return;
      await context.client.session.instructions.entry.put({ sessionID, key: KEY, value });
      injected.add(marker);
    }

    const stop = context.data.listen(({ details }) => {
      if (!details?.type?.startsWith("session.")) return;
      void inject(eventSessionID(details) ?? currentSessionID(context)).catch(() => {});
    });
    void inject(currentSessionID(context)).catch(() => {});
    // Reset the block's label when opencode exits; detached, so it outlives this process.
    const release = () =>
      spawn(WHOAMI, ["--release", "--wait", "3"], { detached: true, stdio: "ignore" }).unref();
    if (REX_BLOCK) process.once("exit", release);
    return () => stop();
  },
});
