import { Notice } from "@/components/ui/notice";
import type { Change } from "@/features/files/operations";
import {
  broughtName,
  dismissFailures,
  useFailures,
} from "@/features/files/organize";
import { baseName, folderOf } from "@/lib/paths";

/** What was not done, for the notice about a change that could not be made. */
function refused(change: Change): string {
  switch (change.kind) {
    case "folder":
      return `${baseName(change.path)} was not made.`;
    case "move":
      return folderOf(change.from) === folderOf(change.to)
        ? `${baseName(change.from)} was not renamed.`
        : `${baseName(change.from)} was not moved.`;
    case "copy":
      return `${baseName(change.from)} was not copied.`;
    case "add":
      return `${broughtName(change.source) ?? baseName(change.path)} was not imported.`;
    case "delete":
      return `${baseName(change.path)} was not deleted.`;
  }
}

/** The changes to the workspace's audio that could not be made, until they are dismissed or a later one is made. */
export function Failures() {
  const failures = useFailures();
  return (
    failures.length > 0 && (
      <Notice
        onDismiss={dismissFailures}
        className="m-2 max-h-32 shrink-0 overflow-y-auto"
      >
        {failures.map((failure, index) => (
          <p key={index}>
            <b className="font-medium text-danger">
              {"change" in failure ? refused(failure.change) : failure.what}
            </b>{" "}
            {failure.why}
          </p>
        ))}
      </Notice>
    )
  );
}
