import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import {
  Menu,
  MenuContent,
  MenuRadioGroup,
  MenuRadioItem,
  MenuTrigger,
} from "@/components/ui/menu";
import { Notice } from "@/components/ui/notice";
import { defaultName, useDevices } from "@/features/recording/devices";
import { updateSettings, useSettings } from "@/features/settings/settings";

const SYSTEM_DEFAULT = "";

/** Picks what a recording of the microphone is made from. One that was picked and is not connected stays picked. */
export function MicrophonePicker() {
  const { settings } = useSettings();
  const { connected, error } = useDevices();
  const picked = settings.recording_device;
  const devices = connected?.devices ?? [];
  const missing =
    picked && connected && !devices.some(({ id }) => id === picked.id);
  const named = defaultName(connected);
  const systemDefault = named ? `System default (${named})` : "System default";
  const pickedLabel = missing
    ? `${picked.name} (not connected)`
    : (picked?.name ?? systemDefault);

  return (
    <>
      <Menu>
        <MenuTrigger
          render={
            <Button
              variant="secondary"
              size="sm"
              aria-label={`Microphone: ${pickedLabel}`}
              title={pickedLabel}
              className="w-full justify-between"
            />
          }
        >
          <span className="min-w-0 truncate">{pickedLabel}</span>
          <Icon name="chevron" className="text-ink-muted" />
        </MenuTrigger>
        <MenuContent className="max-w-[calc(100vw-16px)]">
          <MenuRadioGroup
            value={picked?.id ?? SYSTEM_DEFAULT}
            onValueChange={(id: string) =>
              updateSettings((current) => ({
                ...current,
                recording_device:
                  devices.find((device) => device.id === id) ?? null,
              }))
            }
          >
            <MenuRadioItem value={SYSTEM_DEFAULT} closeOnClick>
              {systemDefault}
            </MenuRadioItem>
            {devices.map((device) => (
              <MenuRadioItem key={device.id} value={device.id} closeOnClick>
                {device.name}
              </MenuRadioItem>
            ))}
            {missing && (
              <MenuRadioItem value={picked.id} disabled>
                {pickedLabel}
              </MenuRadioItem>
            )}
          </MenuRadioGroup>
        </MenuContent>
      </Menu>
      {error && <Notice className="mt-1.5">{error}</Notice>}
    </>
  );
}
