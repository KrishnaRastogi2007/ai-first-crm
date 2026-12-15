import React, { useEffect, useState } from "react";
import { useSelector } from "react-redux";
import { ArrowRight, History, KeyRound, Monitor, Phone } from "lucide-react";
import { api, clearSession } from "../../app/api";
import { formatLabel } from "../../utils/formatLabel";
import "./Account.css";
export default function Account() {
  const user = useSelector((s) => s.auth.user),
    [sessions, set] = useState(null),
    [error, fail] = useState("");
  const createdAt = user.created_at ? new Date(user.created_at) : null;
  const load = () =>
    api("users/me/sessions")
      .then(set)
      .catch((e) => fail(e.message));
  useEffect(() => {
    load();
  }, []);
  return (
    <div className="account-overview">
      <h1>My Account</h1>
      <section className="card account-panel" aria-labelledby="account-profile">
        <h2 id="account-profile">{user.name}</h2>
        <dl className="account-profile">
          <div><dt>Email address</dt><dd>{user.email}</dd></div>
          <div><dt>Role</dt><dd>{formatLabel(user.role)}</dd></div>
          <div><dt>Phone number</dt><dd>{user.phone || "Not set"}</dd></div>
          {createdAt && (
            <div>
              <dt>Created at</dt>
              <dd><time dateTime={user.created_at}>
                {createdAt.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
              </time></dd>
            </div>
          )}
        </dl>
      </section>
      <section className="card account-panel" aria-labelledby="account-settings">
        <h2 id="account-settings">Account Settings</h2>
        <div className="account-settings-actions">
          {user.role !== "compliance_officer" && (
            <a href="#/account/history"><History size={19} /> AI History · Last 24h <ArrowRight size={16} /></a>
          )}
          <a href="#/account/phone"><Phone size={19} aria-hidden="true" /> Phone Number <ArrowRight size={16} aria-hidden="true" /></a>
          <a href="#/account/password"><KeyRound size={19} aria-hidden="true" /> Change Password <ArrowRight size={16} aria-hidden="true" /></a>
        </div>
      </section>
      <section className="card account-panel" aria-labelledby="account-sessions">
        <h2 id="account-sessions">Active Sessions</h2>
        {!sessions && !error && <p role="status">Loading sessionsâ€¦</p>}
        {sessions?.length === 0 && <p>No active sessions.</p>}
        {sessions?.map((s) => (
          <article className="account-session" key={s.id}>
            <Monitor size={20} aria-hidden="true" />
            <div className="account-session-details">
              <strong>{s.device_name || "Device"}</strong>
              {s.is_current && <span className="account-current-session">Current session</span>}
              <small>IP address: {s.ip_address || "Unavailable"}</small>
            </div>
            <button
              type="button"
              onClick={async () => {
                if (!confirm("Revoke this session?")) return;
                try {
                  await api("users/me/sessions/" + s.id, { method: "DELETE" });
                  if (s.is_current) clearSession();
                  else load();
                } catch (e) {
                  fail(e.message);
                }
              }}
            >
              Revoke
            </button>
          </article>
        ))}
        {error && <p role="alert">{error}</p>}
      </section>
    </div>
  );
}
