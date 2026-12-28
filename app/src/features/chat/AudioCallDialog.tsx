import { Dialog, DialogContent } from "@/components/ui/dialog";
import type { AudioCall } from "@/connection/api";
import { callName, type CallEdit } from "@/features/chat/calls";
import type { InsertedSound } from "@/features/chat/chat";
import { dropEdit } from "@/features/chat/generating";
import { AudioCallEditor } from "@/features/chat/AudioCallEditor";
import { voiceShortName } from "@/features/speech/speech";

/** A provider call in full, with its prompt or transcript and parameters open to change. */
export function AudioCallDialog({
  call,
  onClose,
  onInsert,
  onGenerate,
}: {
  /** The call to show; null while the dialog is closed. */
  call: AudioCall | null;
  onClose: () => void;
  onInsert: (inserted: InsertedSound) => void;
  onGenerate: (call: AudioCall, edit: CallEdit) => Promise<void>;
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
        title={call?.kind === "speech" ? "Speech" : "Sound effect"}
        subtitle={
          call && (
            <span className="flex gap-3">
              <span>
                {call.kind === "speech"
                  ? call.speech
                    ? voiceShortName(call.speech.voice)
                    : "ElevenLabs"
                  : call.audio_provider === "chatgpt"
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
          <AudioCallEditor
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
