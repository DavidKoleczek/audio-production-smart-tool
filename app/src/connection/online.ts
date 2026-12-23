import { useSyncExternalStore } from "react";

import { app } from "@/connection/app";
import { AppError } from "@/connection/errors";

/** What a call fails with when the server does not answer. */
export const UNREACHABLE = "unreachable";
// How often the server is asked whether it answers again, while it does not.
const RECONNECT_EVERY_MS = 2000;
// What it is asked, which it answers whatever workspace is shown, and which changes nothing.
const QUESTION = { name: "read_app_workspaces", arguments: {} };

const listeners = new Set<() => void>();
let online = true;
// The question on its way, which every call that fails meanwhile goes by.
let asking: Promise<boolean> | null = null;
let timer: ReturnType<typeof setTimeout> | undefined;

/** Calls `listener` each time the server stops answering or answers again. */
export function onOnlineChange(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Find whether the server answers, and while it does not, go on asking until it does. */
function ask(): Promise<boolean> {
  clearTimeout(timer);
  asking ??= app
    .callServerTool(QUESTION)
    .then(
      () => true,
      () => false,
    )
    .then((answers) => {
      asking = null;
      if (!answers) {
        timer = setTimeout(() => void ask(), RECONNECT_EVERY_MS);
      }
      if (answers !== online) {
        online = answers;
        for (const listener of listeners) {
          listener();
        }
      }
      return answers;
    });
  return asking;
}

/** What `call` answers. When it fails because the server does not answer any more, it fails with `UNREACHABLE`. */
export async function answered<Answer>(call: Promise<Answer>): Promise<Answer> {
  try {
    return await call;
  } catch (cause) {
    if (await ask()) {
      throw cause;
    }
    throw new AppError(
      "Audio Production's server gave no answer.",
      UNREACHABLE,
    );
  }
}

export function isOnline(): boolean {
  return online;
}

/** Whether the server answers. */
export function useOnline(): boolean {
  return useSyncExternalStore(onOnlineChange, isOnline);
}

/** Resolves once the server is known to answer, or not to. */
export function until(answers: boolean): Promise<void> {
  return new Promise((resolve) => {
    if (online === answers) {
      resolve();
      return;
    }
    const stop = onOnlineChange(() => {
      stop();
      resolve();
    });
  });
}
