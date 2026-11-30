import React from "react";
import RunDemo from "./demo.jsx";

const WHAT = [
  ["Searches for you", "Live searches for internships and spring weeks, shaped by your CV, degree and interests."],
  ["Checks every result", "Closed, broken and ineligible listings are filtered out before you see them."],
  ["Plans every stage", "Each company gets colour-coded blocks in your calendar: apply, practice, online assessment, interview."],
  ["Tracks each application", "A board shows where every company is, from To apply through to Offer."],
];

const TOP = [
  { name: "Researcher", role: "Finds opportunities for you", tag: "Live", points: ["Searches the web for spring weeks and internships", "Keeps the ones that fit you, one per company", "Drops closed, wrong-year and out-of-area listings", "Looks again every 2 hours"] },
  { name: "Scheduler", role: "Finds the right time for every step", tag: "Live", points: ["Books an apply block and practice sessions", "Works around every event in your calendar", "Keeps clear of exams and interviews", "Never piles more than three blocks on a day"] },
];
const FILLER = [
  { name: "Application Filler", role: "Fills in the forms for you", tag: "Coming soon", soon: true, points: ["Reads your CV and profile", "Pre-fills application forms", "You review before anything is sent"] },
];

const MIND = [
  ["Fixes clashes", ["with other events automatically"]],
  ["Automatically books or suggests", ["programmes as they open"]],
  ["Schedules smartly", ["and never books before an exam or assignment"]],
  ["Nudges you", ["when a session ends unanswered", "and you don't check in"]],
];

const SYNC = [
  ["Researcher finds", "New programmes that fit your interests"],
  ["You approve", "One tap in the pop-up"],
  ["Scheduler books", "Apply and practice blocks in your free time"],
  ["Personal Assistant looks after it", "Watches, reschedules and chases"],
];

const STEPS = [
  ["Set up your profile", "Add your university, degree, graduation year and interests, then upload your CV."],
  ["Ask the agent", "Describe what you want, for example spring weeks in quant finance."],
  ["Approve what you want", "Pick the ones worth applying for. Nothing reaches your calendar until you do."],
  ["Let it run", "It plans each stage, then keeps your calendar working as things change."],
];


// The Personal Assistant Agent drawn as a mind map: the agent in the middle, an arrow to each thing it does.
function MindMap() {
  const pos = [[155, 65], [805, 65], [155, 235], [805, 235]]; // leaf centres
  return (
    <figure className="mindmap">
      <svg viewBox="0 0 960 300" role="img" aria-label="The Personal Assistant Agent and what it does: fixes clashes with other events, books or suggests programmes as they open, schedules smartly around exams, and nudges you">
        <defs>
          <marker id="mm-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse">
            <path d="M0 0 L10 5 L0 10 z" fill="#5fd08f" />
          </marker>
        </defs>
        {pos.map(([x, y], i) => {
          const sx = x < 480 ? 370 : 590, sy = y < 150 ? 125 : 175, ex = x < 480 ? x + 150 : x - 150;
          return <path key={i} d={`M${sx} ${sy} C ${(sx + ex) / 2} ${sy}, ${(sx + ex) / 2} ${y}, ${ex} ${y}`} fill="none" stroke="#5fd08f" strokeWidth="2" markerEnd="url(#mm-arrow)" />;
        })}
        <rect x="370" y="105" width="220" height="90" rx="24" fill="#1d3d2b" stroke="#5fd08f" strokeWidth="2" />
        <text x="480" y="145" textAnchor="middle" fill="#5fd08f" fontSize="20" fontWeight="700">Personal Assistant</text>
        <text x="480" y="171" textAnchor="middle" fill="#5fd08f" fontSize="20" fontWeight="700">Agent</text>
        {pos.map(([x, y], i) => {
          const [main, subs] = MIND[i];
          const top = y - (subs.length > 1 ? 14 : 8);
          return (
            <g key={i}>
              <rect x={x - 150} y={y - 40} width="300" height="80" rx="18" fill="#163223" stroke="#2f5a42" />
              <text x={x} y={top} textAnchor="middle" fill="#e8f5ec" fontSize="17" fontWeight="700">{main}</text>
              {subs.map((t, j) => <text key={j} x={x} y={top + 22 + j * 17} textAnchor="middle" fill="#a7c4b2" fontSize="12.5">{t}</text>)}
            </g>
          );
        })}
      </svg>
    </figure>
  );
}

export default function Overview({ authed }) {
  const start = authed ? "#/find" : "#/auth?new";
  return (
    <main>
      <section className="wrap hero">
        <p className="eyebrow">Personal agent ecosystem for all your applications</p>
        <h1>Your next opportunity starts <span className="accent">here.</span></h1>
        <p className="sub">
          A team of agents finds internships and spring weeks that fit you, plans every stage of each application in your
          calendar, then keeps working in the background so nothing slips.
        </p>
        <div className="hero-actions">
          <a className="pill pill-lg pill-solid" href={start}>{authed ? "Find opportunities" : "Create your account"}</a>
          {authed && <a className="pill pill-lg" href="#/opportunities">My opportunities</a>}
          <a className="pill pill-lg" href="#/" onClick={(e) => { e.preventDefault(); document.getElementById("how")?.scrollIntoView({ behavior: "smooth" }); }}>See how it works</a>
        </div>
        <RunDemo />
      </section>

      <section className="wrap section" aria-labelledby="what">
        <h2 id="what">What you get</h2>
        <div className="cards">
          {WHAT.map(([t, d]) => (
            <div className="tile card" key={t}>
              <h3>{t}</h3>
              <p>{d}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="wrap section" aria-labelledby="auto">
        <h2 id="auto">Meet your agents</h2>
        <p className="lede">Your personal agent ecosystem for all your applications. Your Researcher and Scheduler find and book, your Personal Assistant keeps it all working, and a fourth agent is on the way. You only make the decisions.</p>
        <div className="agents agents-top">
          {TOP.map((a) => (
            <article className="agent-card" key={a.name}>
              <span className="agent-tag">{a.tag}</span>
              <h3>{a.name}</h3>
              <p className="agent-role">{a.role}</p>
              <ul>{a.points.map((p) => <li key={p}>{p}</li>)}</ul>
            </article>
          ))}
        </div>
        <div className="mm-down" aria-hidden="true">↓ they share one picture of your plan ↓</div>
        <MindMap />
        <div className="mm-down" aria-hidden="true">↓</div>
        <div className="agents agents-solo">
          {FILLER.map((a) => (
            <article className="agent-card soon" key={a.name}>
              <span className="agent-tag">{a.tag}</span>
              <h3>{a.name}</h3>
              <p className="agent-role">{a.role}</p>
              <ul>{a.points.map((p) => <li key={p}>{p}</li>)}</ul>
            </article>
          ))}
        </div>
        <ol className="sync" aria-label="How the agents work together">
          {SYNC.map(([t, d], i) => (
            <li key={t}><strong>{t}</strong><span>{d}</span></li>
          ))}
        </ol>
        <p className="muted sync-note">The Personal Assistant keeps working in the background. They share one picture of your plan, so the Researcher never suggests something that clashes and the Personal Assistant always knows what is new. Interviews are never moved.</p>
      </section>

      <section className="wrap section" id="how" aria-labelledby="how-h">
        <h2 id="how-h">How it works</h2>
        <ol className="steps">
          {STEPS.map(([t, d], i) => (
            <li className="tile" key={t}>
              <span className="step-n">{i + 1}</span>
              <h3>{t}</h3>
              <p>{d}</p>
            </li>
          ))}
        </ol>
      </section>

      <section className="wrap section cta-band">
        <h2>Stop searching. Start applying.</h2>
        <a className="pill pill-lg pill-solid" href={start}>{authed ? "Find opportunities" : "Create your account"}</a>
      </section>
    </main>
  );
}
