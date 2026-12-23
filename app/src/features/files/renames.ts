type Follower = (from: string, to: string) => void;

const followers = new Set<Follower>();

/**
 * Have `follower` called each time an audio file or a folder comes to have another name, so what it keeps by the name
 * goes with it. Anything inside a folder moves with the folder. Returns what stops it.
 */
export function onRenamed(follower: Follower): () => void {
  followers.add(follower);
  return () => {
    followers.delete(follower);
  };
}

/** Say that what was at `from` is at `to` now, so everything the view keeps by its name follows it there. */
export function renamed(from: string, to: string) {
  if (from === to) {
    return;
  }
  for (const follower of followers) {
    follower(from, to);
  }
}

/** Give what `kept` holds under each key to the key `after` makes of it. */
export function rekey<Value>(
  kept: Map<string, Value>,
  after: (key: string) => string,
) {
  const moving = [...kept].filter(([key]) => after(key) !== key);
  for (const [key] of moving) {
    kept.delete(key);
  }
  for (const [key, value] of moving) {
    kept.set(after(key), value);
  }
}
