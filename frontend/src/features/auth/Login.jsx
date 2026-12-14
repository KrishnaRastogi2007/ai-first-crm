import React, { useEffect, useState } from "react";
import { ArrowRight, Eye, EyeOff } from "lucide-react";
import { api, login, write } from "../../app/api";
export default function Login() {
  const token = new URLSearchParams(location.hash.slice(1)).get("token");
  const [signupEnabled, enableSignup] = useState(false);
  useEffect(() => {
    api("auth/registration-status").then(r => enableSignup(r.enabled)).catch(() => {});
  }, []);
  const [mode, setMode] = useState(token !== null ? "reset" : "login"),
    [msg, message] = useState(""),
    [busy, setBusy] = useState(false),
    [showPassword, setShowPassword] = useState(false),
    [resetState, setResetState] = useState("checking"),
    [checkAttempt, retryCheck] = useState(0);

  useEffect(() => {
    if (mode !== "reset") return;
    const controller = new AbortController();
    let expiry;
    const started = performance.now();
    setResetState("checking");
    api("auth/reset-password/check", {
      method: "POST",
      body: JSON.stringify({ token }),
      signal: controller.signal,
    })
      .then(({ expires_in_seconds }) => {
        if (controller.signal.aborted) return;
        const remaining = expires_in_seconds * 1000 - (performance.now() - started);
        setResetState(remaining > 0 ? "valid" : "invalid");
        if (remaining > 0) expiry = setTimeout(() => setResetState("invalid"), remaining);
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          setResetState([400, 422].includes(err.status) ? "invalid" : "unavailable");
        }
      });
    return () => {
      controller.abort();
      clearTimeout(expiry);
    };
  }, [mode, token, checkAttempt]);

  function changeMode(nextMode) {
    if (mode === "reset") history.replaceState(null, "", location.pathname + location.search);
    setMode(nextMode);
    setShowPassword(false);
    message("");
  }
  async function submit(e) {
    e.preventDefault();
    if (mode === "reset" && resetState !== "valid") return;
    const f = new FormData(e.target);
    setBusy(true);
    message("");
    try {
      if (mode === "login") await login(f.get("email"), f.get("password"));
      else if (mode === "register") {
        const email = f.get("email").toLowerCase();
        const username = email.split("@")[0];
        if (username.startsWith("gmail.com") || !email.endsWith("@gmail.com")) {
          message("Check the Gmail username and put @gmail.com at the end.");
          return;
        }
        if (username.length < 6 || username.length > 30 ||
          !/^[a-z0-9]+(?:\.[a-z0-9]+)*$/.test(username) ||
          ["abuse", "postmaster"].includes(username.replaceAll(".", ""))) {
          message("Use a Gmail username with 6 to 30 letters, digits, or single dots between them.");
          return;
        }
        await write("auth/register", Object.fromEntries(f));
        changeMode("login");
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
        changeMode("login");
        message("Password updated. Sign in to continue.");
      }
    } catch (err) {
      if (mode === "reset" && err.status === 400) setResetState("invalid");
      else message(err.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="login">
      <section className="brandpanel">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">SVR</span> SVR CRM
        </div>
        <div className="login-intro">
          <h1>Relationship <span>CRM</span></h1>
          <p>Work Smarter. Connect Better. Grow Faster.</p>
        </div>
      </section>
      <section className="signin">
        {mode === "reset" && resetState !== "valid" ? (
          <div>
            <h2>Reset password</h2>
            {resetState === "checking" && <p role="status">Checking your reset link…</p>}
            {resetState === "invalid" && (
              <>
                <p role="alert">This reset link is invalid, expired, or already used.</p>
                <button type="button" className="primary" onClick={() => changeMode("forgot")}>
                  Request a new reset link
                </button>
              </>
            )}
            {resetState === "unavailable" && (
              <>
                <p role="alert">We couldn’t check your reset link. Please try again.</p>
                <button type="button" className="primary" onClick={() => retryCheck((n) => n + 1)}>
                  Try again
                </button>
              </>
            )}
            <div className="signin-links">
              <button type="button" className="link" onClick={() => changeMode("login")}>Back to sign in</button>
            </div>
          </div>
        ) : (
        <form onSubmit={submit} aria-labelledby="sign-in-heading">
          <h2 id="sign-in-heading">
            {mode === "register" ? "Create account" : mode === "login"
              ? "Welcome back"
              : mode === "forgot"
                ? "Forgot password"
                : "Reset password"}
          </h2>
          <p>
            {mode === "register" ? "Register with your Gmail address." : mode === "login"
              ? "Sign in with your work account."
              : mode === "forgot"
                ? "Enter the email associated with your account."
                : "Choose a new password for your account."}
          </p>
          {mode === "register" && <label>Full name<input name="name" maxLength={100} required /></label>}
          {mode !== "reset" && (
            <label>
              {mode === "register" ? "Gmail address" : "Email address"}
              <input
                name="email"
                type="email"
                autoComplete="username"
                required
              />
            </label>
          )}
          {mode === "register" && (
            <label>
              Phone number
              <input name="phone" type="tel" autoComplete="tel"
                aria-describedby="signup-phone-hint" maxLength={32} required />
              <small id="signup-phone-hint">For India, enter 10 digits. For other countries, include + and the country code.</small>
            </label>
          )}
          {mode !== "forgot" && (
            <div className="login-password">
              <div className="login-password-heading">
                <label htmlFor="login-password">Password</label>
                {mode === "login" && (
                  <button type="button" className="link" disabled={busy} onClick={() => changeMode("forgot")}>
                    Forgot password?
                  </button>
                )}
              </div>
              <div className="password-input">
                <input
                  key={mode}
                  id="login-password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete={mode === "login" ? "current-password" : "new-password"}
                  required
                />
                <button
                  type="button"
                  className="password-visibility"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  onClick={() => setShowPassword(!showPassword)}
                >
                  {showPassword ? <EyeOff size={18} aria-hidden="true" /> : <Eye size={18} aria-hidden="true" />}
                </button>
              </div>
            </div>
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
          {(mode !== "login" || signupEnabled) && (
            <div className="signin-links">
              <button
                type="button"
                className="link"
                disabled={busy}
                onClick={() => changeMode(mode === "login" ? "register" : "login")}
              >
                {mode === "login" ? "Create account" : "Back to sign in"}
              </button>
            </div>
          )}
        </form>
        )}
      </section>
    </main>
  );
}
