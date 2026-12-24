import { Dialog, DialogContent } from "@/components/ui/dialog";
import type { SfxCall } from "@/connection/api";
import { callName, type CallEdit } from "@/features/chat/calls";
import type { SoundSettings } from "@/features/chat/chat";
import { dropEdit } from "@/features/chat/generating";
import { SfxCallEditor } from "@/features/chat/SfxCallEditor";

/** A provider call in full, with its prompt and parameters open to change. */
export function SfxCallDialog({
  call,
  onClose,
  onInsert,
  onGenerate,
}: {
  /** The call to show; null while the dialog is closed. */
  call: SfxCall | null;
  onClose: () => void;
  onInsert: (message: string, settings: SoundSettings) => void;
  onGenerate: (call: SfxCall, edit: CallEdit) => Promise<void>;
}) {
  return (
    <Dialog
      open={call !== null}
      onOpenChange={(next) => {
        if (!next && call) {
          dropEdit(call);
          onClose();
        }
      }}
    >
      <DialogContent
        title="Sound effect"
        subtitle={
          call && (
            <span className="flex gap-3">
              <span>
                {call.audio_provider === "chatgpt"
                  ? "ChatGPT Sound"
                  : "ElevenLabs"}
              </span>
              <span className="truncate">{callName(call)}</span>
              <span>{call.status}</span>
            </span>
          )
        }
        className="sm:max-w-180"
      >
        {call && (
          <SfxCallEditor
            key={call.id}
            call={call}
            onClose={onClose}
            onInsert={onInsert}
            onGenerate={(edit) => onGenerate(call, edit)}
          />
        )}
      </DialogContent>
    </Dialog>
  );
}
