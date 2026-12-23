import { holdUntil } from "@/connection/api";
import { describe } from "@/connection/errors";
import { changeQueue } from "@/features/files/operations";
import { renamed } from "@/features/files/renames";

/**
 * The changes the person makes to the files and folders of the workspace, which show before the server has made them.
 * `organize` makes them. The listing of the audio and what the agents did are read again and again, and both name files.
 */
export const changes = changeQueue({
  readers: ["listing", "activity"],
  onMoved: renamed,
  describe,
});

// The view names a file by where it is about to be, so what is asked of the server about it waits until it is there.
holdUntil(changes.settled);
