import { useEffect, useState } from "react";

import { onDisplay } from "@/connection/app";
import { useOnline } from "@/connection/online";
import { KeyDialog } from "@/features/settings/KeyDialog";
import {
  useWorkspaces,
  useWorkspaceWait,
} from "@/features/workspaces/workspaces";
import { Disconnected } from "@/shell/Disconnected";
import { FirstStep } from "@/shell/FirstStep";
import { Workspace, type Display } from "@/shell/Workspace";

/**
 * The workspace the app shows, or picking one first when it shows none. Everything of a workspace mounts afresh for
 * each, so nothing of the last one shows in the next.
 */
function App() {
  const [display, setDisplay] = useState<Display>({
    fullscreen: false,
    expandable: false,
  });
  const { shown } = useWorkspaces();
  useWorkspaceWait(shown === null);
  const online = useOnline();
  const [dismissed, setDismissed] = useState(false);
  // The next time the server stops is shown again.
  if (online && dismissed) {
    setDismissed(false);
  }

  useEffect(
    () =>
      onDisplay(({ mode, available }) =>
        setDisplay({
          fullscreen: mode === "fullscreen",
          expandable: mode !== "fullscreen" && available.includes("fullscreen"),
        }),
      ),
    [],
  );

  return (
    <>
      {shown === null ? (
        <FirstStep fullscreen={display.fullscreen} />
      ) : (
        <Workspace key={shown} display={display} />
      )}
      <Disconnected
        open={!online && !dismissed}
        onClose={() => setDismissed(true)}
      />
      <KeyDialog />
    </>
  );
}

export default App;
