import { useSyncExternalStore } from "react";

import {
  changeWindowsApp,
  checkForUpdate,
  installAgentProvider,
  installSkill,
  installUpdate,
  readWindowsApp,
  removeSkill,
  type InstalledSkill,
  type WindowsApp,
} from "@/connection/api";
import { AppError } from "@/connection/errors";
import { UNREACHABLE } from "@/connection/online";
import { reloadOnceRestarted } from "@/connection/restart";

const WHILE_UPDATING_MS = 2000;

type Standing = {
  /** Null when the server was started any other way than by the Windows app, as by an agent session. */
  app: WindowsApp | null;
  /** The agent provider being installed, which ends this server and starts it again. */
  installing: string | null;
};

let standing: Standing = { app: null, installing: null };
let timer: ReturnType<typeof setTimeout> | undefined;
const listeners = new Set<() => void>();

function show(change: Partial<Standing>) {
  standing = { ...standing, ...change };
  for (const listener of listeners) {
    listener();
  }
  // An update that fails leaves this server running, which is only learned by asking again.
  clearTimeout(timer);
  if (standing.app?.updating) {
    timer = setTimeout(() => void refreshWindowsApp(), WHILE_UPDATING_MS);
  }
}

/** Read what the Windows app is like, as it changes from its own menu too. What cannot be read leaves it as it was. */
export async function refreshWindowsApp(): Promise<void> {
  try {
    show({ app: await readWindowsApp() });
  } catch {
    show({});
  }
}

// It looks for a newer version once a day, which a page left open hears of when it is come back to.
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && standing.app) {
    void refreshWindowsApp();
  }
});

export async function setStartAtSignIn(on: boolean): Promise<void> {
  show({ app: await changeWindowsApp({ start_at_sign_in: on }) });
}

export async function lookForUpdate(): Promise<void> {
  show({ app: await checkForUpdate() });
}

/**
 * Waits on a call that has the server end. No answer to it is the server having ended, which is not a failure.
 */
async function ending(asked: Promise<WindowsApp>): Promise<void> {
  reloadOnceRestarted();
  try {
    show({ app: await asked });
  } catch (cause) {
    if (!(cause instanceof AppError && cause.reason === UNREACHABLE)) {
      throw cause;
    }
  }
}

/** Install the newer version. */
export function update(): Promise<void> {
  return ending(installUpdate());
}

/** Have the tool installed again with `agentProvider`. */
export async function addAgentProvider(
  agentProvider: Parameters<typeof installAgentProvider>[0],
): Promise<void> {
  show({ installing: agentProvider });
  try {
    await ending(installAgentProvider(agentProvider));
  } catch (cause) {
    show({ installing: null });
    throw cause;
  }
}

export async function setSkill(
  agents: string[],
  mode: InstalledSkill["mode"],
): Promise<void> {
  show({ app: await installSkill(agents, mode) });
}

export async function dropSkill(): Promise<void> {
  show({ app: await removeSkill() });
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useWindowsApp(): Standing {
  return useSyncExternalStore(subscribe, () => standing);
}
