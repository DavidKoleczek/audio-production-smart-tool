import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Notice } from "@/components/ui/notice";
import type { AudioProviderSignIn } from "@/connection/api";
import { useActivity } from "@/features/chat/activity";
import {
  checkProviders,
  elevenLabsSignIn,
  providerLabel,
  useStanding,
} from "@/features/chat/agents";
import { ElevenLabsLink } from "@/features/chat/ElevenLabsLink";
import { countLabel } from "@/lib/format";
import { timeOfDay } from "@/lib/time";
import { copyText } from "@/lib/utils";

const day = new Intl.DateTimeFormat(undefined, {
  month: "short",
  day: "numeric",
});

/** A command to run in a terminal, with a button that copies it. */
function Command({ command }: { command: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="flex min-w-0 items-start gap-1 rounded-sm border border-line bg-field py-1 pr-1 pl-2">
      <code className="min-w-0 flex-1 mono-value font-normal break-all">
        {command}
      </code>
      <Button
        size="sm"
        icon
        aria-label={copied ? "Copied" : "Copy the command"}
        onClick={async () => {
          if (await copyText(command)) {
            setCopied(true);
            setTimeout(() => setCopied(false), 1500);
          }
        }}
      >
        <Icon name={copied ? "check" : "copy"} />
      </Button>
    </div>
  );
}

/**
 * What keeps an agent provider's agents from making sounds in ElevenLabs, and the commands that sign it in. The
 * commands open a browser, so the person runs them in a terminal.
 */
export function SignIn({
  signIn,
  then,
}: {
  signIn: AudioProviderSignIn;
  /** What to do once they have run, as in "send again". */
  then: string;
}) {
  const name = providerLabel(signIn.agent_provider);
  if (signIn.problem !== null) {
    return <Notice title={`${name} cannot run.`}>{signIn.problem}</Notice>;
  }
  return (
    <Notice title={`${name} is not signed in to ElevenLabs.`}>
      Run {signIn.sign_in.length === 1 ? "this" : "these, in order,"} in a
      terminal, then {then}.
      <div className="mt-1.5 flex flex-col gap-1">
        {signIn.sign_in.map((command) => (
          <Command key={command} command={command} />
        ))}
      </div>
    </Notice>
  );
}

/**
 * The workspace's flow and the credits of the account with ElevenLabs, as the agents last saw them, and whether each
 * agent provider can run and is signed in to it, for the settings. Without a workspace there are only the providers.
 */
export function Setup() {
  const { read, flow, credits } = useActivity();
  const { agents, audio, checking, error } = useStanding();
  return (
    <>
      {read && (
        <section className="px-2 pb-2.5">
          <h3 className="mb-1.5 text-label text-ink-muted">ElevenLabs</h3>
          {credits ? (
            <>
              <p>
                <span className="mono-value">
                  {countLabel(credits.used)} of {countLabel(credits.limit)}
                </span>{" "}
                credits used
              </p>
              <p className="mt-1 text-caption text-ink-muted">
                {credits.resets &&
                  `They start over on ${day.format(Date.parse(credits.resets))}. `}
                As they were at {timeOfDay(credits.read)}, before the last
                sound. ElevenLabs counts a few minutes behind.
              </p>
            </>
          ) : (
            <p>Credits show once a sound has been made.</p>
          )}
          {flow ? (
            <div className="mt-1.5 flex items-center justify-between gap-2">
              <span title={flow.name} className="min-w-0 truncate">
                {flow.name}
              </span>
              <ElevenLabsLink
                url={flow.url}
                variant="secondary"
                size="sm"
                className="shrink-0"
              />
            </div>
          ) : (
            <p className="mt-1">
              The agent makes a flow for this workspace with the first sound.
            </p>
          )}
        </section>
      )}
      <section className="px-2 pb-2.5">
        <header className="mb-1.5 flex items-center gap-2">
          <h3 className="text-label text-ink-muted">Agent providers</h3>
          {checking && <LoadingMark />}
          <span className="flex-1" />
          <Button
            size="sm"
            variant="secondary"
            disabled={checking}
            onClick={() => void checkProviders(true)}
          >
            Check again
          </Button>
        </header>
        <div className="flex flex-col gap-1.5">
          {error && <Notice>{error}</Notice>}
          {agents?.agent_providers.map((status) => {
            const signIn = elevenLabsSignIn(audio, status.agent_provider);
            return (
              <div
                key={status.agent_provider}
                className="flex flex-col gap-1.5"
              >
                <p>
                  {providerLabel(status.agent_provider)}{" "}
                  <span className="text-ink-muted">
                    {status.signed_in
                      ? `signed in with ${status.signed_in_with}`
                      : status.installed
                        ? "installed, not signed in"
                        : "not installed"}
                    {status.signed_in &&
                      signIn?.signed_in &&
                      ", and to ElevenLabs"}
                  </span>
                </p>
                {!status.signed_in && status.problem && (
                  <p className="wrap-break-word text-ink-muted">
                    {status.problem}
                  </p>
                )}
                {status.signed_in && signIn && !signIn.signed_in && (
                  <SignIn signIn={signIn} then="check again" />
                )}
              </div>
            );
          })}
          {!agents && !error && (
            <p className="text-ink-muted">Asking each one.</p>
          )}
        </div>
      </section>
    </>
  );
}
