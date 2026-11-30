import React, { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { getToken, setToken, setAuthErrorHandler } from "./api.js";
import { Nav, Footer, usePath, go, read } from "./layout.jsx";
import Overview from "./overview.jsx";
import AuthPage from "./auth.jsx";
import { Forgot, Reset } from "./recover.jsx";
import Profile from "./profile.jsx";
import Find from "./find.jsx";
import DashHeader from "./dashheader.jsx";
import MyOpportunities from "./opps.jsx";
import Calendar from "./calendar.jsx";
import Applications from "./applications.jsx";
import CheckIn from "./checkin.jsx";
import AgentBar from "./agentbar.jsx";
import "./style.css";

const PROTECTED = ["/find", "/opportunities", "/applications", "/calendar", "/profile"];

function App() {
  const raw = usePath();
  const path = raw.split("?")[0];
  const [authed, setAuthed] = useState(() => !!getToken());

  // An expired or invalid token sends you back to sign in.
  useEffect(() => {
    setAuthErrorHandler(() => { setAuthed(false); go("/auth", true); });
  }, []);

  // Redirect using the real address bar so a go() made just before this runs isn't overridden.
  useEffect(() => {
    const current = read().split("?")[0];
    if (PROTECTED.includes(current) && !authed) go("/auth", true);
    else if (current === "/auth" && authed) go("/find", true);
  }, [raw, authed]);

  const [stale, setStale] = useState(false);
  // A new version of the site has been published since this page loaded: offer a refresh, so nobody keeps using an old copy.
  useEffect(() => {
    if (typeof __BUILD_ID__ === "undefined") return;
    let live = true;
    const check = () => fetch(`/version.json?t=${Date.now()}`, { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((v) => { if (live && v && v.build && v.build !== __BUILD_ID__) setStale(true); })
      .catch(() => {});
    check();
    const timer = setInterval(check, 5 * 60_000);
    window.addEventListener("focus", check);
    return () => { live = false; clearInterval(timer); window.removeEventListener("focus", check); };
  }, []);

  const signOut = () => { setToken(null); setAuthed(false); go("/"); };
  const route = PROTECTED.includes(path) && !authed ? "/auth" : path === "/auth" && authed ? "/find" : path;

  const pages = {
    "/": <Overview authed={authed} />,
    "/auth": <AuthPage onAuth={(isNew) => { setAuthed(true); go(isNew ? "/profile" : "/find"); }} />,
    "/forgot": <Forgot />,
    "/reset": <Reset />,
    "/profile": authed && <Profile />,
    "/find": authed && <Find />,
    "/opportunities": authed && <MyOpportunities />,
    "/applications": authed && <Applications />,
    "/calendar": authed && <Calendar />,
  };

  return (
    <>
      {stale && <div className="update-bar" role="status">A new version of Opportune is ready. <button className="link" onClick={() => location.reload()}>Refresh now</button></div>}
      <Nav path={route} authed={authed} onSignOut={signOut} />
      {authed && PROTECTED.includes(route) && <AgentBar />}
      {authed && PROTECTED.includes(route) && <CheckIn path={route} />}
      {authed && PROTECTED.includes(route) && <DashHeader path={route} />}
      {pages[route] ?? <Overview authed={authed} />}
      <Footer />
    </>
  );
}

// Back/forward and "restore tab" can bring back a frozen copy of the page without loading it again: load it properly.
window.addEventListener("pageshow", (e) => { if (e.persisted) location.reload(); });

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <App />
  </StrictMode>
);
