import { Checkbox } from "@base-ui/react/checkbox";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Icon } from "@/components/ui/icon";
import { LoadingMark } from "@/components/ui/loading-mark";
import { Notice } from "@/components/ui/notice";
import { Segmented } from "@/components/ui/segmented";
import {
  listSkillAgents,
  type InstalledSkill,
  type SkillAgent,
  type SkillAgents,
} from "@/connection/api";
import { describe } from "@/connection/errors";
import {
  dropSkill,
  refreshWindowsApp,
  setSkill,
} from "@/features/windows-app/windows-app";
import { cn } from "@/lib/utils";

/** A folder under the person's own, as `~` and the rest. */
function shortFolder(folder: string, home: string): string {
  return folder.toLowerCase().startsWith(home.toLowerCase())
    ? `~${folder.slice(home.length)}`
    : folder;
}

/** Those on this computer first, then by name. */
function inOrder(agents: SkillAgent[]): SkillAgent[] {
  return [...agents].sort(
    (one, other) =>
      Number(other.detected) - Number(one.detected) ||
      one.name.localeCompare(other.name, undefined, { sensitivity: "base" }),
  );
}

function AgentRow({
  name,
  folder,
  tag,
  checked,
  onChange,
}: {
  name: string;
  folder: string;
  tag: string | null;
  checked: boolean;
  /** Absent for one that cannot be changed. */
  onChange?: (checked: boolean) => void;
}) {
  return (
    <label
      className={cn(
        "grid min-h-7 cursor-default grid-cols-[14px_minmax(0,1fr)_auto] items-center gap-x-2.5 rounded-sm px-2 py-1",
        checked ? "text-ink" : "text-ink-muted",
        onChange && "hover:bg-hover",
      )}
    >
      <Checkbox.Root
        checked={checked}
        disabled={!onChange}
        onCheckedChange={(next) => onChange?.(next)}
        className="flex size-3.5 items-center justify-center rounded-[3px] border border-line-control bg-field focus-visible:focus-ring data-checked:border-accent data-checked:bg-accent data-disabled:opacity-60"
      >
        <Checkbox.Indicator className="text-on-accent">
          <Icon name="check" className="size-3" />
        </Checkbox.Indicator>
      </Checkbox.Root>
      <span className="flex min-w-0 items-baseline gap-2">
        <span className="shrink-0">{name}</span>
        <span className="truncate mono-annotation text-ink-muted">
          {folder}
        </span>
      </span>
      {tag && (
        <span
          className={cn(
            "rounded-[3px] px-1.5 text-caption",
            onChange ? "bg-accent-soft text-ink" : "bg-field text-ink-muted",
          )}
        >
          {tag}
        </span>
      )}
    </label>
  );
}

/** The agents the Windows app's Agent Skill is installed for, chosen as setup chooses them. */
export function SkillDialog({
  installed,
  onClose,
}: {
  installed: InstalledSkill | null;
  onClose: () => void;
}) {
  const [listed, setListed] = useState<SkillAgents | null>(null);
  const [chosen, setChosen] = useState<ReadonlySet<string>>(new Set());
  const [mode, setMode] = useState(installed?.mode ?? "symlink");
  const [filter, setFilter] = useState("");
  const [working, setWorking] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  // The agents ticked first are those that have the skill, or those on this computer when none has it yet.
  const [replacing] = useState(installed !== null);

  useEffect(() => {
    let current = true;
    listSkillAgents().then(
      (agents) => {
        if (current) {
          const ticked = agents.agents.filter(({ id, shares, detected }) =>
            replacing
              ? !shares && agents.installed.includes(id)
              : !shares && detected,
          );
          setChosen(new Set(ticked.map(({ id }) => id)));
          setListed(agents);
        }
      },
      (cause: unknown) => current && setProblem(describe(cause)),
    );
    return () => {
      current = false;
    };
  }, [replacing]);

  const finish = (changing: Promise<void>) => {
    setProblem(null);
    setWorking(true);
    changing.then(onClose, (cause: unknown) => {
      setWorking(false);
      setProblem(describe(cause));
      // What did change shows in the settings.
      void refreshWindowsApp();
    });
  };
  const toggle = (id: string, on: boolean) => {
    const next = new Set(chosen);
    if (on) {
      next.add(id);
    } else {
      next.delete(id);
    }
    setChosen(next);
  };

  const looked = filter.trim().toLowerCase();
  const matches = ({ name }: SkillAgent) => name.toLowerCase().includes(looked);
  const own = inOrder(
    listed?.agents.filter((agent) => !agent.shares && matches(agent)) ?? [],
  );
  const shared =
    "universal".includes(looked) ||
    listed?.agents.some((agent) => agent.shares && matches(agent));

  return (
    <Dialog open onOpenChange={(open) => !open && !working && onClose()}>
      <DialogContent title="Agent Skill" className="sm:max-w-120">
        <div className="flex min-h-0 flex-auto flex-col gap-3 overflow-y-auto px-5 py-4">
          {listed === null && problem === null && (
            <p role="status" className="flex items-center gap-2 text-ink-muted">
              <LoadingMark />
              Finding agents...
            </p>
          )}
          {listed !== null && (
            <>
              <div className="flex flex-[1_0_auto] flex-col overflow-hidden rounded-md border border-line">
                <input
                  type="text"
                  value={filter}
                  placeholder="Filter agents"
                  aria-label="Filter agents"
                  spellCheck={false}
                  autoComplete="off"
                  onChange={(event) => setFilter(event.target.value)}
                  className="h-8 shrink-0 border-b border-line bg-field px-2.5 text-label text-ink outline-none placeholder:text-ink-faint focus-visible:bg-panel"
                />
                <div
                  role="group"
                  aria-label="Agents"
                  className="h-49 shrink-0 grow overflow-y-auto p-1"
                >
                  {shared && (
                    <AgentRow
                      name="Universal"
                      folder={shortFolder(listed.shared, listed.home)}
                      tag="Always"
                      checked
                    />
                  )}
                  {own.map(({ id, name, folder, detected }) => (
                    <AgentRow
                      key={id}
                      name={name}
                      folder={shortFolder(folder, listed.home)}
                      tag={
                        listed.installed.includes(id)
                          ? "Installed"
                          : detected
                            ? "Found"
                            : null
                      }
                      checked={chosen.has(id)}
                      onChange={(on) => toggle(id, on)}
                    />
                  ))}
                </div>
              </div>
              {/* With no agent chosen there is nothing to link or to copy. */}
              {chosen.size > 0 && (
                <Segmented
                  label="Method"
                  full
                  value={mode}
                  onChange={setMode}
                  options={[
                    { value: "symlink", label: "Symlink" },
                    { value: "copy", label: "Copy" },
                  ]}
                />
              )}
            </>
          )}
          {problem && <Notice>{problem}</Notice>}
        </div>
        <DialogFooter>
          {installed && (
            <Button
              variant="danger"
              disabled={working}
              onClick={() => finish(dropSkill())}
            >
              Remove
            </Button>
          )}
          <span className="flex-1" />
          {working && <LoadingMark />}
          <Button variant="secondary" onClick={onClose} disabled={working}>
            Cancel
          </Button>
          <Button
            variant="primary"
            disabled={working || listed === null}
            onClick={() => finish(setSkill([...chosen], mode))}
          >
            {installed ? "Save" : "Install"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
