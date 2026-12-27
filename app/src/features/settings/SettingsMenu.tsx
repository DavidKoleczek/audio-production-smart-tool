import { useState } from "react";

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
import { KeyDialog } from "@/features/settings/KeyDialog";
import { updateSettings, useSettings } from "@/features/settings/settings";
import { SkillDialog } from "@/features/windows-app/SkillDialog";
import {
  refreshWindowsApp,
  useWindowsApp,
} from "@/features/windows-app/windows-app";
import {
  VersionAndUpdate,
  WindowsAppSettings,
} from "@/features/windows-app/WindowsAppSettings";
import { APP_NAME, VERSION } from "@/lib/brand";

// A host that serves no version still gets the app's name there.
const VERSION_LABEL = VERSION ? `v${VERSION}` : APP_NAME;

/**
 * The app's theme, the microphone it records, its hotkeys, the account with ElevenLabs and its API key, the agent
 * providers, what the Windows app keeps when it runs the server, and the version.
 */
export function SettingsMenu() {
  const { settings, error } = useSettings();
  const { app: windowsApp } = useWindowsApp();
  const newer = windowsApp?.update ?? null;
  const label = newer === null ? "Settings" : `Settings (v${newer} is out)`;
  const [open, setOpen] = useState(false);
  // Outside the menu, which closes as a dialog opens.
  const [choosingSkill, setChoosingSkill] = useState(false);
  const [showingKey, setShowingKey] = useState(false);

  return (
    <>
      <Popover
        open={open}
        // A microphone may have been connected, or an agent provider signed in, since they were read.
        onOpenChange={(opening) => {
          setOpen(opening);
          if (opening) {
            void refreshDevices();
            void checkProviders();
            if (windowsApp) {
              void refreshWindowsApp();
            }
          }
        }}
      >
        <Tooltip content={label}>
          <PopoverTrigger
            render={
              <Button size="sm" icon aria-label={label} className="relative" />
            }
          >
            <Icon name="sliders" />
            {newer !== null && (
              <span className="absolute top-0.5 right-0.5 size-1.5 rounded-full bg-accent" />
            )}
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
          {windowsApp && (
            <WindowsAppSettings
              windowsApp={windowsApp}
              onChooseSkill={() => {
                setOpen(false);
                setChoosingSkill(true);
              }}
            />
          )}
          {error && <Notice className="mx-1 mb-1">{error}</Notice>}
          <hr className="-mx-1 my-1 border-line" />
          <button
            type="button"
            className="flex h-7 w-full cursor-default items-center rounded-sm px-2 text-left hover:bg-hover"
            onClick={() => {
              setOpen(false);
              setShowingKey(true);
            }}
          >
            ElevenLabs API key
          </button>
          <hr className="-mx-1 my-1 border-line" />
          {windowsApp ? (
            <VersionAndUpdate label={VERSION_LABEL} windowsApp={windowsApp} />
          ) : (
            <p className="flex h-6 items-center px-2 mono-annotation text-ink-muted">
              {VERSION_LABEL}
            </p>
          )}
        </PopoverContent>
      </Popover>
      {choosingSkill && windowsApp && (
        <SkillDialog
          installed={windowsApp.skill}
          onClose={() => setChoosingSkill(false)}
        />
      )}
      {showingKey && <KeyDialog onClose={() => setShowingKey(false)} />}
    </>
  );
}
