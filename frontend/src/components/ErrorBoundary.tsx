import { Component, type ReactNode } from "react";

/** If a page crashes, show a message in its place instead of a blank screen.
 *  (React only offers this through a class component.) */
export class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="card stack">
        <h2 style={{ margin: 0 }}>This page ran into a problem</h2>
        <span className="subtle">Your papers and chats are safe. Reload to try again, or open another page from the menu.</span>
        <div className="error">{this.state.error.message}</div>
        <div><button className="primary" onClick={() => window.location.reload()}>Reload</button></div>
      </div>
    );
  }
}
