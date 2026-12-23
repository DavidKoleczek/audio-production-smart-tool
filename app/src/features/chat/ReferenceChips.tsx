import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import type { Reference } from "@/features/chat/chat";
import { baseName } from "@/lib/paths";
import { cn } from "@/lib/utils";

/**
 * The files that go with a message, for the agent to work from, by their names. With `onRemove`, each can be taken off
 * again.
 */
export function ReferenceChips({
  references,
  onRemove,
  className,
}: {
  references: Pick<Reference, "id" | "name" | "arriving" | "error">[];
  onRemove?: (id: string) => void;
  className?: string;
}) {
  return (
    <ul
      aria-label="Attached files"
      className={cn("flex max-w-full flex-wrap gap-1", className)}
    >
      {references.map(({ id, name, arriving, error }) => (
        <li
          key={id}
          title={error ? `${name} was not attached. ${error}` : name}
          className={cn(
            "flex h-6 max-w-48 min-w-0 items-center gap-1 rounded-sm border bg-panel px-1.5 text-label",
            error ? "border-danger text-danger" : "border-line",
          )}
        >
          {arriving ? (
            <LoadingMark size={12} />
          ) : (
            <Icon
              name={error ? "warning" : "file"}
              label={error ? "Not attached" : undefined}
              className={error ? undefined : "text-ink-muted"}
            />
          )}
          <span className="truncate">{baseName(name)}</span>
          {onRemove && (
            <button
              type="button"
              aria-label={`Remove ${name}`}
              onClick={() => onRemove(id)}
              className="-mr-1 grid size-4.5 shrink-0 place-items-center rounded-sm text-ink-muted hover:bg-hover hover:text-ink"
            >
              <Icon name="close" />
            </button>
          )}
        </li>
      ))}
    </ul>
  );
}
