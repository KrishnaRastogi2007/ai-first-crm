import React, { useEffect, useState } from "react";
import { useSelector } from "react-redux";
import {
  ContactRound,
  CalendarCheck,
  MessagesSquare,
  MessageSquareText,
  Users,
  Mail,
  ShieldCheck,
  NotebookPen,
  CircleUser,
  LogOut,
  Menu,
  LayoutDashboard,
} from "lucide-react";
import Login from "./features/auth/Login";
import Workspace from "./pages/Workspace";
import ChatPanel from "./components/ai/ChatPanel";
import Products from "./features/compliance/Products";
import MailDelivery from "./features/mail/MailDelivery";
import WhatsAppTemplates from "./features/communication/WhatsAppTemplates";
import AnalyticsDashboard from "./features/analytics/AnalyticsDashboard";
import Account from "./features/account/Account";
import ChatHistory from "./features/account/ChatHistory";
import AccountSettings from "./features/account/AccountSettings";
import { logout } from "./app/api";
import { formatLabel } from "./utils/formatLabel";
const sections = [
  ["analytics", "Dashboard", LayoutDashboard],
  ["hcps", "HCP Directory", ContactRound],
  ["interactions", "Interactions", NotebookPen],
  ["followups", "Follow-ups", CalendarCheck],
  ["chat", "AI Assistant", MessagesSquare],
  ["users", "Users", Users],
  ["audit", "Audit History", ShieldCheck],
  ["products", "Products", NotebookPen],
  ["whatsapp-templates", "WhatsApp Templates", MessageSquareText],
  ["mail", "Mail Delivery", Mail],
  ["account", "My Account", CircleUser],
];
const accountPages = ["#/account", "#/account/history", "#/account/phone", "#/account/password"];

function readAccountPage() {
  return accountPages.find((hash) => hash === window.location.hash);
}

export default function App() {
  const user = useSelector((s) => s.auth.user);
  return user ? <Shell key={user.id} user={user} /> : <Login />;
}
function Shell({ user }) {
  const canViewAnalytics = ["admin", "sales_manager", "field_representative", "compliance_officer"].includes(user.role);
  const [page, go] = useState(
      canViewAnalytics ? "analytics" : user.role === "compliance_officer" ? "account" : "hcps",
    ),
    [menu, setMenu] = useState(false),
    [accountPage, setAccountPage] = useState(readAccountPage);
  useEffect(() => {
    const sync = () => setAccountPage(readAccountPage());
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);
  const activePage = accountPage ? "account" : page;
  const allowed = sections.filter(
    ([id]) =>
      id === "account" ||
      (user.role === "compliance_officer" && ["analytics", "audit", "hcps", "interactions", "followups", "users", "products", "mail"].includes(id)) ||
      (user.role !== "compliance_officer" &&
        (id !== "analytics" || canViewAnalytics) &&
        (!["audit", "mail", "whatsapp-templates"].includes(id) || user.role === "admin") &&
        (id !== "users" || ["admin", "sales_manager"].includes(user.role))),
  );
  const title = allowed.find(([id]) => id === activePage)[1];
  return (
    <div className={`shell${activePage === "analytics" ? " analytics-shell" : ""}`}>
      <aside id="workspace-navigation" className={menu ? "open" : ""}>
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">SVR</span> SVR CRM
        </div>
        <nav aria-label="Workspace">
          {allowed.map(([id, label, Icon]) => (
            <button
              key={id}
              className={activePage === id ? "active" : ""}
              aria-current={activePage === id ? "page" : undefined}
              onClick={() => {
                go(id);
                if (id === "account") window.location.hash = "/account";
                else if (readAccountPage()) window.location.hash = "";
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
      <main className={`content${activePage === "analytics" ? " analytics-content" : ""}`}>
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
          {activePage === "account" ? (
            accountPage === "#/account/history"
              ? (user.role === "compliance_officer" ? <Account /> : <ChatHistory />)
              : accountPage && accountPage !== "#/account"
              ? <AccountSettings key={accountPage} phonePage={accountPage === "#/account/phone"} />
              : <Account />
          ) : activePage === "analytics" && canViewAnalytics ? (
            <AnalyticsDashboard role={user.role} />
          ) : activePage === "products" ? (
            <Products role={user.role} />
          ) : activePage === "mail" ? (
            <MailDelivery remindersOnly={user.role === "compliance_officer"} />
          ) : activePage === "whatsapp-templates" && user.role === "admin" ? (
            <WhatsAppTemplates />
          ) : activePage === "chat" ? (
            <ChatPanel />
          ) : (
            <Workspace key={page} page={page} title={title} user={user} />
          )}
        </section>
      </main>
    </div>
  );
}
