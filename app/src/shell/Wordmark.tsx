import mark from "../../public/favicon.svg?raw";

import { APP_NAME } from "@/lib/brand";
import { cn } from "@/lib/utils";

/** The app's name in the brand's type, with the accent square where a period would be. */
export function Wordmark({ className }: { className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-baseline text-[14px]/4 font-semibold tracking-[-0.015em] whitespace-nowrap text-ink",
        className,
      )}
    >
      {APP_NAME}
      <span
        aria-hidden
        className="ml-[0.12em] inline-block size-[0.3em] shrink-0 bg-accent"
      />
    </span>
  );
}

/**
 * The app's mark, as `public/favicon.svg` draws it. Where it stands alone, with no wordmark beside it to name it, it
 * takes a `label`.
 */
export function AppMark({ label }: { label?: string }) {
  return (
    <span
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
      className="block size-5 shrink-0 [&>svg]:block [&>svg]:size-full"
      dangerouslySetInnerHTML={{ __html: mark }}
    />
  );
}
