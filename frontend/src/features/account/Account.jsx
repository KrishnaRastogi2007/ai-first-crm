import React, { useEffect, useState } from "react";
import { useSelector } from "react-redux";
import { api, clearSession } from "../../app/api";
import { formatLabel } from "../../utils/formatLabel";
export default function Account() {
  const user = useSelector((s) => s.auth.user),
    [sessions, set] = useState([]),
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
    <>
      <h1>My Account</h1>
      <div className="card">
        <h2>{user.name}</h2>
        <p>
          {user.email} · {formatLabel(user.role)}
        </p>
        {createdAt && (
          <p>
            Created at:{" "}
            <time dateTime={user.created_at}>
              {createdAt.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
            </time>
          </p>
        )}
        <div className="actions">
          <button type="button" onClick={() => { window.location.hash = "/account/phone"; }}>Phone Number</button>
          <button type="button" onClick={() => { window.location.hash = "/account/password"; }}>Change Password</button>
        </div>
        <h3>Active Sessions</h3>
        {sessions.map((s) => (
          <article key={s.id}>
            {s.device_name || "Device"}
            {s.is_current && " · Current session"}
            {" · IP address: "}
            {s.ip_address || "Unavailable"}
            <button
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
      </div>
    </>
  );
}
