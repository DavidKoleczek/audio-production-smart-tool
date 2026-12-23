import { uploadFile } from "@/connection/api";

// How much of a file goes up in one call, before base64 makes it a third longer.
const PIECE_BYTES = 2 * 1024 * 1024;

/** An id for an upload, which the server takes as 16 to 64 hex digits. */
export function newUploadId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join(
    "",
  );
}

function base64(bytes: Uint8Array): string {
  let binary = "";
  // In runs, since a call takes only so many arguments.
  for (let at = 0; at < bytes.length; at += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(at, at + 0x8000));
  }
  return btoa(binary);
}

/** Send a file up in pieces under `upload`, reading each from the disk as it goes, so a long recording fits in memory. */
export async function sendFile(upload: string, file: File): Promise<void> {
  // An empty file goes up as one empty piece, for the server to say what is wrong with it.
  for (let offset = 0; offset === 0 || offset < file.size;) {
    const piece = file.slice(offset, offset + PIECE_BYTES);
    const data = base64(new Uint8Array(await piece.arrayBuffer()));
    await uploadFile(upload, file.name, offset, data);
    offset += PIECE_BYTES;
  }
}
