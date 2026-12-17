import { Component, type ErrorInfo, type ReactNode } from "react";
import { report } from "../errorReporter";

/** Catches a crash while drawing the page, tells the admin inbox, and shows a calm message instead of a blank screen.
 *  With `resetKey` (the page address), moving to another page clears the message, so one broken page does not take the others with it. */
export class ErrorBoundary extends Component<{ children: ReactNode; resetKey?: string }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch(error: Error, info: ErrorInfo) { report("render", `${error.name}: ${error.message}`, `${error.stack ?? ""}\n${info.componentStack ?? ""}`); }
  componentDidUpdate(prev: { resetKey?: string }) { if (this.state.failed && prev.resetKey !== this.props.resetKey) this.setState({ failed: false }); }
  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="center-page"><div className="stack" style={{ maxWidth: 480 }}>
        <h1 className="h1">Something went wrong</h1>
        <p>This page could not be shown. The team has been told. Reloading usually fixes it.</p>
        <button className="btn primary" onClick={() => location.reload()}>Reload the page</button>
      </div></div>
    );
  }
}
