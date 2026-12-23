import { SettingsMenu } from "@/features/settings/SettingsMenu";
import { WorkspacePicker } from "@/features/workspaces/WorkspacePicker";
import { APP_NAME } from "@/lib/brand";
import { cn } from "@/lib/utils";
import { useBreakpoint } from "@/shell/breakpoint";
import { NotRunning } from "@/shell/NotRunning";
import { AppMark, Wordmark } from "@/shell/Wordmark";

/** Picking a workspace, in place of everything else, until the app shows one. */
export function FirstStep({ fullscreen }: { fullscreen: boolean }) {
  const [root, breakpoint] = useBreakpoint();
  return (
    <div
      ref={root}
      className={cn(
        "flex flex-col overflow-hidden bg-canvas text-ink",
        fullscreen ? "h-dvh" : "h-140",
      )}
    >
      <header className="flex h-11 shrink-0 items-center gap-2 border-b border-line bg-panel pr-2 pl-3">
        {breakpoint === "narrow" ? (
          <AppMark label={APP_NAME} />
        ) : (
          <h1 className="flex shrink-0 items-center gap-2">
            <AppMark />
            <Wordmark />
          </h1>
        )}
        <span className="flex-1" />
        <NotRunning compact={breakpoint === "narrow"} />
        <SettingsMenu />
      </header>
      <main className="flex min-h-0 flex-1 justify-center overflow-y-auto px-4 py-8">
        <section
          aria-labelledby="choose-workspace"
          className="w-full max-w-110"
        >
          <h2 id="choose-workspace" className="text-title">
            Choose a workspace
          </h2>
          <p className="mt-1 mb-4 text-ink-muted">
            Your project's top-level folder. The app keeps its audio in the
            folder's .audio-production.
          </p>
          <WorkspacePicker />
        </section>
      </main>
    </div>
  );
}
