import React, { useState } from "react";
import { useSelector } from "react-redux";
import {
  Layers3,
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
const sections = [
  ["hcps", "HCP directory", ContactRound],
  ["interactions", "Interactions", NotebookPen],
  ["followups", "Follow-ups", CalendarCheck],
  ["chat", "AI assistant", MessagesSquare],
  ["users", "Users", Users],
  ["audit", "Audit history", ShieldCheck],
  ["account", "My account", CircleUser],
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
      <aside className={menu ? "open" : ""}>
        <div className="brand">
          <Layers3 /> Fieldwork
        </div>
        <span className="navlabel">WORKSPACE</span>
        <nav>
          {allowed.map(([id, label, Icon]) => (
            <button
              key={id}
              className={page === id ? "active" : ""}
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
          <small>{user.role.replaceAll("_", " ")}</small>
          <button onClick={() => logout().catch(() => {})}>
            <LogOut size={15} />
            Sign out
          </button>
        </div>
      </aside>
      <main className="content">
        <header>
          <button
            className="mobile"
            onClick={() => setMenu(!menu)}
            aria-label="Toggle navigation"
          >
            <Menu />
          </button>
          Workspace <span>/</span> <strong>{title}</strong>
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
