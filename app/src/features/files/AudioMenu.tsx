import type { ReactNode } from "react";

import { Icon } from "@/components/ui/icon";
import { MenuItem, MenuSeparator } from "@/components/ui/menu";
import { showInFileManager } from "@/connection/api";
import { AppError } from "@/connection/errors";
import { ImportItems } from "@/features/files/FileControls";
import { fileManager, pathIn, shortDirectory } from "@/features/files/listing";
import { report } from "@/features/files/organize";
import type { Entry } from "@/features/files/tree";
import type { AudioTree } from "@/features/files/useAudioTree";
import { baseName } from "@/lib/paths";
import { copyText } from "@/lib/utils";

/**
 * The items of the menu a right click opens in the tree of the workspace's audio: on an entry, for it or for everything
 * selected, or with null on the space under the entries. What the files are picked for comes first.
 */
export function AudioMenu({
  tree,
  entry,
  one,
  several,
}: {
  tree: AudioTree;
  entry: Entry | null;
  /** The items for picking a file. */
  one: (name: string) => ReactNode;
  /** Those for picking several, or the files in a folder, whose name they then come with. */
  several: (names: string[], folder: string) => ReactNode;
}) {
  const { explorer, listing } = tree;
  const picked = [...explorer.selection.paths];

  const making = (path: string) => (
    <MenuItem onClick={() => explorer.newFolder(path)}>
      <Icon name="folder-add" />
      New folder
    </MenuItem>
  );
  const pasting = (path: string) => (
    <MenuItem disabled={!explorer.pastes} onClick={() => explorer.paste(path)}>
      <Icon name="paste" />
      Paste
    </MenuItem>
  );
  const clipping = (paths: string[]) => {
    const held = paths.every((path) => !explorer.renames(path));
    return (
      <>
        <MenuItem disabled={held} onClick={() => explorer.clip(true)}>
          <Icon name="cut" />
          Cut
        </MenuItem>
        <MenuItem disabled={held} onClick={() => explorer.clip(false)}>
          <Icon name="copy" />
          Copy
        </MenuItem>
      </>
    );
  };
  const renaming = (path: string) => (
    <MenuItem
      disabled={!explorer.renames(path)}
      onClick={() => explorer.rename(path)}
    >
      <Icon name="rename" />
      Rename
    </MenuItem>
  );
  // Where entries are on this machine: their full paths to copy, and the file manager to show one in. "" is the
  // directory.
  const locating = (paths: string[]) => {
    if (!listing) {
      return null;
    }
    const { directory } = listing;
    const [only] = paths.length === 1 ? paths : [];
    return (
      <>
        <MenuItem
          onClick={() =>
            void copyText(
              paths.map((path) => pathIn(directory, path)).join("\n"),
            ).then((copied) => {
              if (!copied) {
                report(
                  "The path was not copied.",
                  new AppError("The app could not write to the clipboard."),
                );
              }
            })
          }
        >
          <Icon name="copy" />
          Copy as path
        </MenuItem>
        {only !== undefined && (
          <MenuItem
            onClick={() =>
              void showInFileManager(only || null).catch((cause: unknown) =>
                report(
                  `${only ? baseName(only) : shortDirectory(directory)} was not shown in ${fileManager(directory)}.`,
                  cause,
                ),
              )
            }
          >
            <Icon name="folder" />
            Open in {fileManager(directory)}
          </MenuItem>
        )}
      </>
    );
  };
  const deleting = (paths: string[]) => (
    <MenuItem
      disabled={paths.some((path) => !explorer.renames(path))}
      onClick={explorer.remove}
      className="text-danger"
    >
      <Icon name="delete" />
      Delete
    </MenuItem>
  );

  if (entry === null) {
    return (
      <>
        <ImportItems folder="" />
        {making("")}
        {pasting("")}
        <MenuSeparator />
        {locating([""])}
      </>
    );
  }
  const { path } = entry;
  if (picked.length > 1) {
    return (
      <>
        {several(explorer.filesOf(picked), "")}
        <MenuSeparator />
        {clipping(picked)}
        <MenuSeparator />
        {locating(picked)}
        <MenuSeparator />
        {deleting(picked)}
      </>
    );
  }
  if (entry.folder) {
    return (
      <>
        {several(explorer.filesOf([path]), baseName(path))}
        <MenuSeparator />
        <ImportItems folder={path} />
        {making(path)}
        <MenuSeparator />
        {clipping([path])}
        {pasting(path)}
        {renaming(path)}
        <MenuSeparator />
        {locating([path])}
        <MenuSeparator />
        {deleting([path])}
      </>
    );
  }
  return (
    <>
      {one(path)}
      <MenuSeparator />
      {clipping([path])}
      {pasting(path)}
      {renaming(path)}
      {making(path)}
      <MenuSeparator />
      {locating([path])}
      <MenuSeparator />
      {deleting([path])}
    </>
  );
}
