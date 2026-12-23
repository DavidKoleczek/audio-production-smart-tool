import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";

/** Your audio and the chats as a popover in the top bar, where there is no room for the pane beside the tabs. */
export function AudioSwitcher({
  open,
  onOpenChange,
  children,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  children: ReactNode;
}) {
  return (
    <Popover open={open} onOpenChange={onOpenChange}>
      <PopoverTrigger render={<Button size="sm" className="min-w-0 shrink" />}>
        <Icon name="waveform" />
        <span className="min-w-0 truncate text-body font-medium">
          Your audio
        </span>
        <Icon name="chevron" className="text-ink-muted" />
      </PopoverTrigger>
      <PopoverContent
        label="Your audio"
        align="start"
        className="h-80 w-82 max-w-[calc(100vw-16px)] overflow-hidden p-0"
      >
        {children}
      </PopoverContent>
    </Popover>
  );
}
