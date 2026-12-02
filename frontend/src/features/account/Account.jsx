import React, { useEffect, useState } from "react";
import { useDispatch, useSelector } from "react-redux";
import { api, write, clearSession } from "../../app/api";
import { formatLabel } from "../../utils/formatLabel";
import { setUser } from "../../app/store";
export default function Account() {
  const dispatch = useDispatch();
  const user = useSelector((s) => s.auth.user),
    [sessions, set] = useState([]),
    [error, fail] = useState(""),
    [phoneStatus, setPhoneStatus] = useState(""),
    [savingPhone, setSavingPhone] = useState(false);
  const load = () =>
    api("users/me/sessions")
      .then(set)
      .catch((e) => fail(e.message));
  useEffect(() => {
    load();
  }, []);
  async function updatePhone(e) {
    e.preventDefault();
    const phone = new FormData(e.currentTarget).get("phone");
    setSavingPhone(true);
    setPhoneStatus("");
    fail("");
    try {
      dispatch(setUser(await write("users/me", { phone }, "PATCH")));
      setPhoneStatus("Phone number updated.");
    } catch (e) {
      fail(e.message);
    } finally {
      setSavingPhone(false);
    }
  }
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
      <h1>My Account</h1>
      <div className="card">
        <h2>{user.name}</h2>
        <p>
          {user.email} · {formatLabel(user.role)}
        </p>
        <form onSubmit={updatePhone}>
          <label>
            Phone number
            <input name="phone" type="tel" autoComplete="tel" defaultValue={user.phone ?? ""}
              aria-describedby="account-phone-hint" maxLength={32} required />
            <small id="account-phone-hint">For India, enter 10 digits. For other countries, include + and the country code.</small>
          </label>
          <button className="primary" disabled={savingPhone}>Save phone number</button>
          {phoneStatus && <p role="status">{phoneStatus}</p>}
        </form>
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
        <form onSubmit={change}>
          <h3>Change Password</h3>
          {["current_password", "new_password", "confirm_password"].map((k) => (
            <label key={k}>
              {formatLabel(k)}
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
