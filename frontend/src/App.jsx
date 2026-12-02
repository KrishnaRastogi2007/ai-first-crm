import React, { useState } from "react";
import { useSelector } from "react-redux";
import {
  ContactRound,
  CalendarCheck,
  MessagesSquare,
  Users,
  ShieldCheck,
  NotebookPen,
  CircleUser,
  LogOut,
  Menu,
} from "lucide-react";
import Login from "./features/auth/Login";
import Workspace from "./pages/Workspace";
import ChatPanel from "./components/ai/ChatPanel";
import Account from "./features/account/Account";
import { logout } from "./app/api";
import { formatLabel } from "./utils/formatLabel";
const sections = [
  ["hcps", "HCP Directory", ContactRound],
  ["interactions", "Interactions", NotebookPen],
  ["followups", "Follow-ups", CalendarCheck],
  ["chat", "AI Assistant", MessagesSquare],
  ["users", "Users", Users],
  ["audit", "Audit History", ShieldCheck],
  ["account", "My Account", CircleUser],
];
export default function App() {
  const user = useSelector((s) => s.auth.user);
  return user ? <Shell key={user.id} user={user} /> : <Login />;
}
function Shell({ user }) {
  const [page, go] = useState(
      user.role === "compliance_officer" ? "account" : "hcps",
    ),
    [menu, setMenu] = useState(false);
  const allowed = sections.filter(
    ([id]) =>
      id === "account" ||
      (user.role !== "compliance_officer" &&
        (id !== "audit" || user.role === "admin") &&
        (id !== "users" || ["admin", "sales_manager"].includes(user.role))),
  );
  const title = allowed.find(([id]) => id === page)[1];
  return (
    <div className="shell">
      <aside id="workspace-navigation" className={menu ? "open" : ""}>
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">SVR</span> SVR CRM
        </div>
        <nav aria-label="Workspace">
          {allowed.map(([id, label, Icon]) => (
            <button
              key={id}
              className={page === id ? "active" : ""}
              aria-current={page === id ? "page" : undefined}
              onClick={() => {
                go(id);
                setMenu(false);
              }}
            >
              <Icon size={18} />
              {label}
            </button>
          ))}
        </nav>
        <div className="identity">
          <b>{user.name}</b>
          <small>{formatLabel(user.role)}</small>
          <button onClick={() => logout().catch(() => {})}>
            <LogOut size={15} />
            Sign out
          </button>
        </div>
      </aside>
      <main className="content">
        <header className="mobile-header">
          <button
            className="mobile"
            onClick={() => setMenu(!menu)}
            aria-label="Toggle navigation"
            aria-expanded={menu}
            aria-controls="workspace-navigation"
          >
            <Menu />
          </button>
          <strong>SVR CRM</strong>
        </header>
        <section className="body">
          {page === "account" ? (
            <Account />
          ) : page === "chat" ? (
            <ChatPanel />
          ) : (
            <Workspace key={page} page={page} title={title} user={user} />
          )}
        </section>
      </main>
    </div>
  );
}
