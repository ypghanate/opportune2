import React, { useState } from "react";
import { api } from "./api.js";
import { go } from "./layout.jsx";

// "Forgot password?": ask for an email, then (from the link in it) choose a new password.
export function Forgot() {
  const [email, setEmail] = useState("");
  const [done, setDone] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setError("");
    const clean = email.trim().toLowerCase();
    if (!/^\S+@\S+\.\S+$/.test(clean)) return setError("Enter a valid email address.");
    setBusy(true);
    try {
      const r = await api.forgotPassword(clean);
      setDone(r.message || "If that email has an account, a reset link is on its way.");
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="wrap center-page">
      <form className="form-card" onSubmit={submit} noValidate>
        <h1>Forgot your password?</h1>
        {done ? (
          <>
            <p className="notice" role="status">{done}</p>
            <p className="muted">Nothing arrived? Check your spam folder, or try again in a few minutes.</p>
          </>
        ) : (
          <>
            <p className="muted">Enter your email and we will send you a link to choose a new password.</p>
            <label className="field">Email
              <input type="email" value={email} onChange={(e) => { setEmail(e.target.value); setError(""); }} autoComplete="email" autoFocus />
            </label>
            {error && <p className="notice notice-err" role="alert">{error}</p>}
            <button className="pill pill-lg pill-solid full" disabled={busy}>{busy ? "Sending…" : "Send reset link"}</button>
          </>
        )}
        <p className="muted center"><button type="button" className="link" onClick={() => go("/auth")}>Back to sign in</button></p>
      </form>
    </main>
  );
}

export function Reset() {
  const token = new URLSearchParams(location.hash.split("?")[1] || "").get("token") || "";
  const [pw, setPw] = useState("");
  const [again, setAgain] = useState("");
  const [done, setDone] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setError("");
    if (pw.length < 10) return setError("Use a password of at least 10 characters.");
    if (pw !== again) return setError("The two passwords do not match.");
    setBusy(true);
    try {
      await api.resetPassword(token, pw);
      setDone(true);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="wrap center-page">
      <form className="form-card" onSubmit={submit} noValidate>
        <h1>Choose a new password</h1>
        {!token ? (
          <>
            <p className="notice notice-err" role="alert">This link is not complete. Ask for a new one.</p>
            <button type="button" className="pill pill-lg pill-solid full" onClick={() => go("/forgot")}>Get a new link</button>
          </>
        ) : done ? (
          <>
            <p className="notice" role="status">Your password has been changed.</p>
            <button type="button" className="pill pill-lg pill-solid full" onClick={() => go("/auth")}>Sign in</button>
          </>
        ) : (
          <>
            <label className="field">New password
              <input type="password" value={pw} onChange={(e) => { setPw(e.target.value); setError(""); }} autoComplete="new-password" autoFocus />
              <small className="muted">At least 10 characters.</small>
            </label>
            <label className="field">Type it again
              <input type="password" value={again} onChange={(e) => { setAgain(e.target.value); setError(""); }} autoComplete="new-password" />
            </label>
            {error && <p className="notice notice-err" role="alert">{error}{error.includes("expired") && <> <button type="button" className="link" onClick={() => go("/forgot")}>Get a new link</button></>}</p>}
            <button className="pill pill-lg pill-solid full" disabled={busy}>{busy ? "Saving…" : "Save new password"}</button>
          </>
        )}
      </form>
    </main>
  );
}
