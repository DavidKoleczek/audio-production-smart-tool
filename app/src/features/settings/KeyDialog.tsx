import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Notice } from "@/components/ui/notice";
import {
  clearElevenLabsKey,
  enterElevenLabsKey,
  readElevenLabsKey,
  type ElevenLabsKeyStatus,
} from "@/connection/api";
import { describe } from "@/connection/errors";
import { ElevenLabsLink } from "@/features/chat/ElevenLabsLink";

const CREATE_URL = "https://elevenlabs.io/app/developers/api-keys";

function where(status: ElevenLabsKeyStatus): string {
  if (status.source === "environment") {
    return status.saved
      ? "Using ELEVENLABS_API_KEY from the environment. A saved key is also stored as a fallback."
      : "Using ELEVENLABS_API_KEY from the environment.";
  }
  return status.source === "saved"
    ? "Saved in this computer's credential store."
    : "No API key set. Required for speech to text.";
}

/**
 * Shows ElevenLabs API key status and prompts for or removes a saved key via a local server dialog so the key never
 * passes through the view.
 */
export function KeyDialog({ onClose }: { onClose: () => void }) {
  const [status, setStatus] = useState<ElevenLabsKeyStatus | null>(null);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let current = true;
    readElevenLabsKey().then(
      (read) => current && setStatus(read),
      (cause: unknown) => current && setError(describe(cause)),
    );
    return () => {
      current = false;
    };
  }, []);

  const change = async (changing: Promise<ElevenLabsKeyStatus>) => {
    setError(null);
    try {
      setStatus(await changing);
    } catch (cause) {
      setError(describe(cause));
    }
  };
  const enter = async () => {
    setAsking(true);
    await change(enterElevenLabsKey());
    setAsking(false);
  };

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent title="ElevenLabs API key" className="sm:max-w-110">
        <div className="flex flex-col gap-3 px-5 py-4">
          {status ? <p>{where(status)}</p> : !error && <LoadingMark />}
          <p className="text-caption text-ink-muted">
            Entered in a local dialog on this computer and saved in the OS
            credential store.
          </p>
          {asking && (
            <Notice tone="neutral" icon="monitor">
              Enter the key in the dialog that opened on this computer.
            </Notice>
          )}
          {error && <Notice onDismiss={() => setError(null)}>{error}</Notice>}
        </div>
        <DialogFooter className="justify-end">
          {status?.source === null && (
            <ElevenLabsLink
              url={CREATE_URL}
              label="Create a key"
              className="mr-auto"
            />
          )}
          {status?.saved && (
            <Button
              variant="secondary"
              disabled={asking}
              onClick={() => void change(clearElevenLabsKey())}
            >
              Remove saved key
            </Button>
          )}
          <Button
            variant="primary"
            disabled={asking}
            onClick={() => void enter()}
          >
            {asking && <LoadingMark />}
            {status?.saved ? "Replace key" : "Enter key"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
