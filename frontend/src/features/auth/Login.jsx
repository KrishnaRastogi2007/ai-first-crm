import React, { useEffect, useState } from "react";
import { ArrowRight, Activity, ShieldCheck, Layers3 } from "lucide-react";
import { api, login, write } from "../../app/api";
export default function Login() {
  const token = new URLSearchParams(location.hash.slice(1)).get("token");
  const [signupEnabled, enableSignup] = useState(false);
  useEffect(() => {
    api("auth/registration-status").then(r => enableSignup(r.enabled)).catch(() => {});
  }, []);
  const [mode, setMode] = useState(token ? "reset" : "login"),
    [msg, message] = useState(""),
    [busy, setBusy] = useState(false);
  async function submit(e) {
    e.preventDefault();
    const f = new FormData(e.target);
    setBusy(true);
    message("");
    try {
      if (mode === "login") await login(f.get("email"), f.get("password"));
      else if (mode === "register") {
        await write("auth/register", Object.fromEntries(f));
        setMode("login");
        message("Account created. Sign in to continue.");
      }
      else if (mode === "forgot") {
        await write("auth/forgot-password", { email: f.get("email") });
        message("If your account is eligible, check your email.");
      } else {
        await write("auth/reset-password", {
          token,
          new_password: f.get("password"),
        });
        history.replaceState(null, "", "/");
        setMode("login");
        message("Password updated. Sign in to continue.");
      }
    } catch (err) {
      message(err.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="login">
      <section className="brandpanel">
        <div className="brand">
          <Layers3 /> Fieldwork
        </div>
        <div>
          <span className="eyebrow">HEALTHCARE CRM</span>
          <h1>
            Your field
            <br />
            workspace.
          </h1>
          <div className="pulse">
            <Activity size={96} strokeWidth={1} />
          </div>
          <p>HCP relationships, interactions and follow-ups in one place.</p>
        </div>
        <small>Fieldwork · Commercial Operations</small>
      </section>
      <section className="signin">
        <form onSubmit={submit}>
          <ShieldCheck size={32} />
          <h2>
            {mode === "register" ? "Create account" : mode === "login"
              ? "Welcome back"
              : mode === "forgot"
                ? "Forgot password"
                : "Reset password"}
          </h2>
          <p>
            {mode === "register" ? "Register with your work email." : mode === "login"
              ? "Sign in with your work account."
              : mode === "forgot"
                ? "Enter the email associated with your account."
                : "Choose a new password for your account."}
          </p>
          {mode === "register" && <label>Full name<input name="name" maxLength={100} required /></label>}
          {mode !== "reset" && (
            <label>
              Work email
              <input
                name="email"
                type="email"
                autoComplete="username"
                required
              />
            </label>
          )}
          {mode !== "forgot" && (
            <label>
              Password
              <input
                name="password"
                type="password"
                autoComplete={
                  mode === "login" ? "current-password" : "new-password"
                }
                required
              />
            </label>
          )}
          {msg && <p role="status">{msg}</p>}
          <button className="primary" disabled={busy}>
            {busy
              ? "Please wait…"
              : mode === "register" ? "Create account" : mode === "login"
                ? "Sign in"
                : mode === "forgot"
                  ? "Send reset link"
                  : "Save password"}{" "}
            <ArrowRight size={16} />
          </button>
          <button
            type="button"
            className="link"
            onClick={() => {
              setMode(mode === "login" ? "forgot" : "login");
              message("");
            }}
          >
            {mode === "login" ? "Forgot password?" : "Back to sign in"}
          </button>
          {signupEnabled && mode === "login" && <button type="button" className="link"
            onClick={() => { setMode("register"); message(""); }}>Create account</button>}
        </form>
      </section>
    </main>
  );
}
