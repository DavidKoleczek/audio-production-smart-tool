import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Notice } from "@/components/ui/notice";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { Segmented } from "@/components/ui/segmented";
import { Tooltip } from "@/components/ui/tooltip";
import { checkProviders } from "@/features/chat/agents";
import { Setup } from "@/features/chat/Setup";
import { refreshDevices } from "@/features/recording/devices";
import { HotkeyFields } from "@/features/recording/HotkeyFields";
import { MicrophonePicker } from "@/features/recording/MicrophonePicker";
import { updateSettings, useSettings } from "@/features/settings/settings";
import { APP_NAME, VERSION } from "@/lib/brand";

// A host that serves no version still gets the app's name there.
const VERSION_LABEL = VERSION ? `v${VERSION}` : APP_NAME;

/**
 * The app's theme, the microphone it records, its hotkeys, the account with ElevenLabs, the agent providers, and its
 * version.
 */
export function SettingsMenu() {
  const { settings, error } = useSettings();

  return (
    <Popover
      // A microphone may have been connected, or an agent provider signed in, since they were read.
      onOpenChange={(open) => {
        if (open) {
          void refreshDevices();
          void checkProviders();
        }
      }}
    >
      <Tooltip content="Settings">
        <PopoverTrigger
          render={<Button size="sm" icon aria-label="Settings" />}
        >
          <Icon name="sliders" />
        </PopoverTrigger>
      </Tooltip>
      <PopoverContent
        label="Settings"
        className="max-h-(--available-height) w-80 overflow-y-auto"
      >
        <div className="px-2 pt-2 pb-2.5">
          <p className="mb-1.5 text-label text-ink-muted">Theme</p>
          <Segmented
            label="Theme"
            size="sm"
            full
            value={settings.theme}
            onChange={(theme) =>
              updateSettings((current) => ({ ...current, theme }))
            }
            options={[
              { value: "system", label: "System", icon: "monitor" },
              { value: "light", label: "Light", icon: "sun" },
              { value: "dark", label: "Dark", icon: "moon" },
            ]}
          />
        </div>
        <div className="px-2 pb-2.5">
          <p className="mb-1.5 text-label text-ink-muted">Microphone</p>
          <MicrophonePicker />
        </div>
        <HotkeyFields />
        <Setup />
        {error && <Notice className="mx-1 mb-1">{error}</Notice>}
        <hr className="-mx-1 my-1 border-line" />
        <p className="flex h-6 items-center px-2 mono-annotation text-ink-muted">
          {VERSION_LABEL}
        </p>
      </PopoverContent>
    </Popover>
  );
}
