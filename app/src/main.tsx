import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./styles/index.css";
import App from "./App.tsx";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { TooltipProvider } from "@/components/ui/tooltip";
import { Notice } from "@/components/ui/notice";
import { describe } from "@/connection/errors";
import { connect } from "@/connection/app";
import { until } from "@/connection/online";
import { loadSettings } from "@/features/settings/settings";
import { refreshWindowsApp } from "@/features/windows-app/windows-app";
import { refreshWorkspaces } from "@/features/workspaces/workspaces";

const root = createRoot(document.getElementById("root")!);

try {
  await connect();
  // Before the view first paints, so it opens in the person's theme and layout, on the workspace the app shows.
  // Both wait for a server that does not answer, which the app then says.
  await Promise.race([
    Promise.all([loadSettings(), refreshWorkspaces(), refreshWindowsApp()]),
    until(false),
  ]);
  root.render(
    <StrictMode>
      <TooltipProvider>
        <ErrorBoundary what="The app" className="m-4">
          <App />
        </ErrorBoundary>
      </TooltipProvider>
    </StrictMode>,
  );
} catch (cause) {
  root.render(
    <Notice title="Could not connect to the host." className="m-4">
      {describe(cause)}
    </Notice>,
  );
}
