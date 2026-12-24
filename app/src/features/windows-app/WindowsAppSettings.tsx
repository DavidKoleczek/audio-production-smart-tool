import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { Switch } from "@/components/ui/switch";
import type { InstalledSkill, WindowsApp } from "@/connection/api";
import { describe } from "@/connection/errors";
import {
  lookForUpdate,
  setStartAtSignIn,
  update,
} from "@/features/windows-app/windows-app";

/** Who the Agent Skill is installed for, as the skills CLI names them. */
function skillFor(skill: InstalledSkill | null): string {
  if (skill === null) {
    return "Not installed";
  }
  const [first, second, ...more] = skill.agents;
  if (more.length > 0) {
    return `${first}, ${second}, and ${more.length} more`;
  }
  return skill.agents.join(" and ") || "Installed";
}

/** What the Windows app keeps: whether it starts at sign-in, and its Agent Skill. */
export function WindowsAppSettings({
  windowsApp,
  onChooseSkill,
}: {
  windowsApp: WindowsApp;
  onChooseSkill: () => void;
}) {
  const [problem, setProblem] = useState<string | null>(null);
  return (
    <section className="px-2 pb-2.5">
      <h3 className="mb-1.5 text-label text-ink-muted">This computer</h3>
      <Switch
        className="flex h-6"
        checked={windowsApp.start_at_sign_in}
        onChange={(on) => {
          setProblem(null);
          setStartAtSignIn(on).catch((cause: unknown) =>
            setProblem(describe(cause)),
          );
        }}
      >
        Start when I sign in
      </Switch>
      <div className="mt-1.5 flex items-center gap-2">
        <p className="min-w-0 flex-1 truncate">
          Agent Skill{" "}
          <span className="text-ink-muted">{skillFor(windowsApp.skill)}</span>
        </p>
        <Button variant="secondary" size="sm" onClick={onChooseSkill}>
          {windowsApp.skill ? "Change" : "Install"}
        </Button>
      </div>
      {problem && <Notice className="mt-1.5">{problem}</Notice>}
    </section>
  );
}

/** The version, with the newer one the Windows app has found, or a look for one. */
export function VersionAndUpdate({
  label,
  windowsApp,
}: {
  /** This version. */
  label: string;
  windowsApp: WindowsApp;
}) {
  const [checking, setChecking] = useState(false);
  const [looked, setLooked] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const newer = windowsApp.update;

  const check = () => {
    setProblem(null);
    setChecking(true);
    lookForUpdate()
      .then(() => setLooked(true))
      .catch((cause: unknown) => setProblem(describe(cause)))
      .finally(() => setChecking(false));
  };
  const install = () => {
    setProblem(null);
    update().catch((cause: unknown) => setProblem(describe(cause)));
  };

  return (
    <div className="px-2 pb-1">
      <div className="flex h-6 items-center gap-2">
        <p className="flex-1 mono-annotation text-ink-muted">{label}</p>
        {windowsApp.updating ? (
          <p role="status" className="text-label">
            Updating to v{newer}...
          </p>
        ) : newer !== null ? (
          <Button variant="primary" size="sm" onClick={install}>
            Update to v{newer}
          </Button>
        ) : (
          <Button
            variant="secondary"
            size="sm"
            disabled={checking}
            onClick={check}
          >
            {checking
              ? "Checking..."
              : looked
                ? "Up to date"
                : "Check for updates"}
          </Button>
        )}
      </div>
      {problem && <Notice className="mt-1.5">{problem}</Notice>}
    </div>
  );
}
