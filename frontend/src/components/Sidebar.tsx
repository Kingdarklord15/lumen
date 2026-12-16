import { useEffect } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { useWorkspace } from "../context/WorkspaceContext";
import { TYPE_LABEL } from "./common";

function Item({ to, label, end = false, disabled = false }: { to: string; label: string; end?: boolean; disabled?: boolean }) {
  return (
    <NavLink to={to} end={end} className={({ isActive }) => `nav-item ${isActive ? "active" : ""} ${disabled ? "disabled" : ""}`}>
      {label}
    </NavLink>
  );
}

export function WorkspaceSwitcher() {
  const { workspaces, activeId } = useWorkspace();
  const nav = useNavigate();
  return (
    <select
      value={activeId ?? ""}
      onChange={(e) => (e.target.value === "__new" ? nav("/workspaces/new") : e.target.value && nav(`/w/${e.target.value}`))}
      aria-label="Active workspace"
    >
      <option value="">Choose a workspace…</option>
      {workspaces.map((w) => (
        <option key={w.id} value={w.id}>
          {w.name} · {TYPE_LABEL[w.type]}
        </option>
      ))}
      <option value="__new">+ New workspace</option>
    </select>
  );
}

export function Sidebar() {
  const { active, activeId } = useWorkspace();
  const { pathname } = useLocation();
  const base = activeId ? `/w/${activeId}` : "";

  useEffect(() => {            // on narrow screens the menu scrolls sideways: keep the current page in view
    document.querySelector(".nav-item.active")?.scrollIntoView({ inline: "center", block: "nearest" });
  }, [pathname]);

  return (
    <aside className="sidebar">
      <div className="brand"><span className="brand-dot" /> Lumen</div>
      <Item to="/" label="Home" end />
      <Item to="/workspaces" label="Workspaces" />
      <Item to="/figures" label="Figure Search" />
      <Item to="/claims" label="Claim Check" />

      <div className="nav-group">Workspace</div>
      <div style={{ padding: "0 4px" }}><WorkspaceSwitcher /></div>
      {activeId ? (
        <>
          <Item to={base} label="Overview" end />
          {active?.type === "researcher" ? <Item to={`${base}/profile`} label="Researcher profile" /> : null}
          <Item to={`${base}/library`} label="Library" />
          <Item to={`${base}/ask`} label="Ask (chat)" />
          <Item to={`${base}/sources`} label="Sources & Jobs" />
          <div className="nav-group">Insights</div>
          <Item to={`${base}/trends`} label="Trend Radar" />
          <Item to={`${base}/review`} label="Lit Review & Gaps" />
          <Item to={`${base}/compare`} label="Compare & Chat" />
        </>
      ) : (
        <span className="small faint sidebar-hint" style={{ padding: "4px 8px" }}>Pick or create a workspace to see its pages.</span>
      )}
    </aside>
  );
}
