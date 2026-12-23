import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/menu";
import { Tooltip } from "@/components/ui/tooltip";
import type { FileSort } from "@/connection/api";
import { listedDirectory, refreshAudio } from "@/features/files/listing";
import { bringInChosen } from "@/features/files/organize";
import type { AudioTree } from "@/features/files/useAudioTree";

/** The ways audio comes into a folder of the workspace, "" for the top, for a menu. */
export function ImportItems({
  folder,
  onImported,
}: {
  folder: string;
  /** Takes the names of the files that came in, once they are listed. */
  onImported?: (names: string[]) => void;
}) {
  const choose = async (folders: boolean) => {
    const into = listedDirectory();
    const names = await bringInChosen(folders, folder);
    await refreshAudio();
    // Another workspace may show by the time the person has chosen.
    if (listedDirectory() === into) {
      onImported?.(names);
    }
  };
  return (
    <>
      <MenuItem onClick={() => void choose(false)}>
        <Icon name="import" />
        Import audio files
      </MenuItem>
      <MenuItem onClick={() => void choose(true)}>
        <Icon name="folder" />
        Import a folder
      </MenuItem>
    </>
  );
}

/** Brings audio into the folder the selection is in. */
export function ImportMenu({ tree }: { tree: AudioTree }) {
  return (
    <Menu>
      <Tooltip content="Import audio">
        <MenuTrigger render={<Button size="sm" aria-label="Import" />}>
          <Icon name="import" />
          <span className="@max-[17rem]/files:hidden">Import</span>
        </MenuTrigger>
      </Tooltip>
      <MenuContent>
        <ImportItems folder={tree.explorer.here} />
      </MenuContent>
    </Menu>
  );
}

/** Switches a list between name order and the latest first. */
export function SortButton({
  sort,
  onSort,
}: {
  sort: FileSort;
  onSort: (sort: FileSort) => void;
}) {
  const latest = sort === "latest";
  return (
    <Tooltip content={latest ? "Sort by name" : "Sort by latest"}>
      <Button
        size="sm"
        icon
        aria-label="Sort by latest"
        aria-pressed={latest}
        onClick={() => onSort(latest ? "name" : "latest")}
      >
        <Icon name="sort" />
      </Button>
    </Tooltip>
  );
}

/** Closes everything that opens in a list at once, or opens it once nothing is open. */
export function ExpandAllButton({
  what,
  anyOpen,
  disabled,
  onToggle,
}: {
  what: "folders" | "chats";
  anyOpen: boolean;
  disabled: boolean;
  onToggle: (open: boolean) => void;
}) {
  const label = `${anyOpen ? "Collapse" : "Expand"} all ${what}`;
  return (
    <Tooltip content={label}>
      <Button
        size="sm"
        icon
        aria-label={label}
        disabled={disabled}
        onClick={() => onToggle(!anyOpen)}
      >
        <Icon name={anyOpen ? "collapse-all" : "expand-all"} />
      </Button>
    </Tooltip>
  );
}

/** What organizes the workspace's audio, beside Import: a new folder, the order, and every folder closed or open. */
export function AudioControls({ tree }: { tree: AudioTree }) {
  const { explorer, arrangement } = tree;
  const folders = explorer.rows.filter((row) => row.folder);
  return (
    <>
      <Tooltip content="New folder">
        <Button
          size="sm"
          icon
          aria-label="New folder"
          onClick={() => explorer.newFolder()}
        >
          <Icon name="folder-add" />
        </Button>
      </Tooltip>
      <SortButton sort={arrangement.sort} onSort={arrangement.onSort} />
      <ExpandAllButton
        what="folders"
        anyOpen={folders.some((row) => row.open)}
        // A filter has every folder open until it is cleared.
        disabled={folders.length === 0 || tree.filtering}
        onToggle={(open) =>
          arrangement.onClosed(() => (open ? [] : explorer.folders))
        }
      />
    </>
  );
}
