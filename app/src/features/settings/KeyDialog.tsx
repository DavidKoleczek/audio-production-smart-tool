import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Notice } from "@/components/ui/notice";
import type { ElevenLabsKeyStatus } from "@/connection/api";
import { ElevenLabsLink } from "@/features/chat/ElevenLabsLink";
import {
  closeKeyDialog,
  dismissKeyError,
  openKeyDialog,
  promptElevenLabsKey,
  removeElevenLabsKey,
  useElevenLabsKey,
} from "@/features/settings/elevenlabs-key";

const CREATE_URL = "https://elevenlabs.io/app/developers/api-keys";

function where(status: ElevenLabsKeyStatus): string {
  if (status.source === "environment") {
    return status.saved
      ? "Using ELEVENLABS_API_KEY from the environment. A saved key is also stored as a fallback."
      : "Using ELEVENLABS_API_KEY from the environment.";
  }
  return status.source === "saved"
    ? "Saved in this computer's credential store."
    : "No API key set. Required for speech and speech to text.";
}

/**
 * Shown in speech forms and chat when no ElevenLabs API key is configured, with a direct button to add one.
 */
export function MissingKeyNotice({ className }: { className?: string }) {
  return (
    <Notice title="ElevenLabs API key required." className={className}>
      <Button
        size="sm"
        variant="secondary"
        onClick={openKeyDialog}
        className="mt-1.5 flex"
      >
        Add API key
      </Button>
    </Notice>
  );
}

/**
 * Shows ElevenLabs API key status and prompts for or removes a saved key via a local server dialog so the key never
 * passes through the view. Mounted once at the root and opened via `openKeyDialog`.
 */
export function KeyDialog() {
  const { open, status, asking, error } = useElevenLabsKey();
  if (!open) {
    return null;
  }

  return (
    <Dialog open onOpenChange={(next) => !next && closeKeyDialog()}>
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
          {error && <Notice onDismiss={dismissKeyError}>{error}</Notice>}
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
              onClick={() => void removeElevenLabsKey()}
            >
              Remove saved key
            </Button>
          )}
          <Button
            variant="primary"
            disabled={asking}
            onClick={() => void promptElevenLabsKey()}
          >
            {asking && <LoadingMark />}
            {status?.saved ? "Replace key" : "Enter key"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
