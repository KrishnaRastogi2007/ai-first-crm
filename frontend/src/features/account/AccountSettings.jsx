import React, { useState } from "react";
import { useDispatch, useSelector } from "react-redux";
import { clearSession, write } from "../../app/api";
import { setUser } from "../../app/store";
import { formatLabel } from "../../utils/formatLabel";

export default function AccountSettings({ phonePage }) {
  const dispatch = useDispatch();
  const phone = useSelector((state) => state.auth.user.phone);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");

  async function save(event) {
    event.preventDefault();
    const fields = Object.fromEntries(new FormData(event.currentTarget));
    setBusy(true);
    setError("");
    setStatus("");
    try {
      if (phonePage) {
        dispatch(setUser(await write("users/me", fields, "PATCH")));
        setStatus("Phone number updated.");
      } else {
        await write("auth/change-password", fields);
        window.location.hash = "/account";
        clearSession();
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <a href="#/account">Back to My Account</a>
      <h1>{phonePage ? "Phone Number" : "Change Password"}</h1>
      <div className="card">
        <form onSubmit={save}>
          {phonePage ? (
            <label>
              Phone number
              <input name="phone" type="tel" autoComplete="tel" defaultValue={phone ?? ""}
                aria-describedby="account-phone-hint" maxLength={32} required />
              <small id="account-phone-hint">For India, enter 10 digits. For other countries, include + and the country code.</small>
            </label>
          ) : (
            ["current_password", "new_password", "confirm_password"].map((name) => (
              <label key={name}>
                {formatLabel(name)}
                <input name={name} type="password" required
                  autoComplete={name === "current_password" ? "current-password" : "new-password"} />
              </label>
            ))
          )}
          <button className="primary" disabled={busy}>
            {phonePage ? "Save phone number" : "Update password"}
          </button>
          {status && <p role="status">{status}</p>}
          {error && <p role="alert">{error}</p>}
        </form>
      </div>
    </>
  );
}
