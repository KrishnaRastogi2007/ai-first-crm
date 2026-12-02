import React, { useEffect, useState } from "react";
import { useSelector } from "react-redux";
import { api, write, clearSession } from "../../app/api";
export default function Account() {
  const user = useSelector((s) => s.auth.user),
    [sessions, set] = useState([]),
    [error, fail] = useState("");
  const load = () =>
    api("users/me/sessions")
      .then(set)
      .catch((e) => fail(e.message));
  useEffect(() => {
    load();
  }, []);
  async function change(e) {
    e.preventDefault();
    try {
      await write(
        "auth/change-password",
        Object.fromEntries(new FormData(e.target)),
      );
      clearSession();
    } catch (e) {
      fail(e.message);
    }
  }
  return (
    <>
      <h1>My account</h1>
      <div className="card">
        <h2>{user.name}</h2>
        <p>
          {user.email} · {user.role.replaceAll("_", " ")}
        </p>
        <h3>Active sessions</h3>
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
        <form onSubmit={change}>
          <h3>Change password</h3>
          {["current_password", "new_password", "confirm_password"].map((k) => (
            <label key={k}>
              {k.replace("_", " ")}
              <input required name={k} type="password" />
            </label>
          ))}
          <button className="primary">Update password</button>
        </form>
        {error && <p role="alert">{error}</p>}
      </div>
    </>
  );
}
