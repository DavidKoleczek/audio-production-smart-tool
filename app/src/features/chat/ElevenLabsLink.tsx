import type { ComponentProps } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { openLink } from "@/connection/app";
import { cn } from "@/lib/utils";

/** A button that leaves the app for `url` in ElevenLabs, so it takes the pointer and the color of a link. */
export function ElevenLabsLink({
  url,
  label = "Open in ElevenLabs",
  className,
  ...props
}: { url: string; label?: string } & Omit<
  ComponentProps<typeof Button>,
  "onClick" | "children" | "className"
> & { className?: string }) {
  return (
    <Button
      onClick={() => openLink(url)}
      className={cn("cursor-pointer hover:text-accent-ink", className)}
      {...props}
    >
      {label}
      <Icon name="link-out" />
    </Button>
  );
}
