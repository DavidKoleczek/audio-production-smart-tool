import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/**
 * An invitation for a place with nothing in it yet, on the canvas with one pastel tile. Never for an error; those are
 * notices.
 */
export function EmptyState({
  tile,
  tileClassName,
  title,
  action,
  className,
}: {
  tile: ReactNode;
  tileClassName: string;
  title: string;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center gap-2 bg-canvas px-6 py-8 text-center",
        className,
      )}
    >
      <div
        className={cn(
          "my-2 grid size-16 place-items-center rounded-xl text-on-pastel",
          tileClassName,
        )}
      >
        {tile}
      </div>
      <p className="text-title">{title}</p>
      {action}
    </div>
  );
}
