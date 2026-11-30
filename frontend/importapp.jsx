import React, { useMemo, useState } from "react";
import { api } from "./api.js";
import { useMeta } from "./meta.js";
import BUILTIN from "./companies.json";

// Where each application can be when it is added: what extra detail the form asks for at that point.
const STAGES = [
  ["applied", "Applied, waiting to hear"],
  ["to_apply", "Still to apply"],
  ["oa", "Online assessment"],
  ["interview", "Interview"],
  ["assessment_centre", "Assessment centre"],
  ["offer", "Offer"],
  ["rejected", "Rejected"],
];
const TYPES = [["spring week", "Spring week"], ["internship", "Internship"]];

const WHEN = {
  oa: { label: "Online assessment deadline", type: "datetime-local", minutes: "How long it takes (minutes, optional)" },
  interview: { label: "Interview date and time", type: "datetime-local", minutes: "How long it lasts (minutes, optional)" },
  assessment_centre: { label: "Assessment centre date and time", type: "datetime-local", minutes: "How long it lasts (minutes, optional)" },
};

const EMPTY = { company: "", kind: "spring week", stage: "applied", title: "", url: "", deadline: "", applied_on: "", when: "", duration_minutes: "", note: "" };


// A searchable dropdown: click to see the whole list, type to narrow it, pick with the mouse or the arrow keys + Enter.
function CompanyPicker({ value, onChange, list }) {
  const [open, setOpen] = useState(false);
  const [hi, setHi] = useState(0);
  // the list that ships with the page, plus anything extra the backend sends, so the picker is never short
  const all = useMemo(() => [...new Map([...BUILTIN, ...(list || [])].map((c) => [c.toLowerCase(), c])).values()].sort((a, b) => a.localeCompare(b)), [list]);
  const q = value.trim().toLowerCase();
  const shown = useMemo(() => {
    if (!q) return all.slice(0, 120);
    // names that start with what you typed come first, then names with a word that starts with it, then names containing it
    const rank = (c) => { const l = c.toLowerCase(); return l.startsWith(q) ? 0 : l.split(/[\s&.\-/(]+/).some((w) => w.startsWith(q)) ? 1 : l.includes(q) ? 2 : 3; };
    return all.map((c) => [rank(c), c]).filter(([r]) => r < 3).sort((x, y) => x[0] - y[0] || x[1].localeCompare(y[1])).slice(0, 40).map(([, c]) => c);
  }, [all, q]);
  const exact = all.some((c) => c.toLowerCase() === q);
  const pick = (c) => { onChange(c); setOpen(false); };
  function key(e) {
    if (e.key === "ArrowDown") { e.preventDefault(); setOpen(true); setHi((h) => Math.min(h + 1, shown.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setHi((h) => Math.max(h - 1, 0)); }
    else if (e.key === "Enter" && open && shown[hi]) { e.preventDefault(); pick(shown[hi]); }
    else if (e.key === "Escape") setOpen(false);
  }
  return (
    <div className="combo">
      <input value={value} required maxLength={80} autoComplete="off" role="combobox" aria-expanded={open}
        placeholder="Start typing a company, or click to browse"
        onFocus={() => setOpen(true)} onClick={() => setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 150)}
        onChange={(e) => { onChange(e.target.value); setOpen(true); setHi(0); }} onKeyDown={key} />
      <button type="button" className="combo-arrow" tabIndex={-1} aria-label="Show companies" onMouseDown={(e) => { e.preventDefault(); setOpen((o) => !o); }}>▾</button>
      {open && (
        <ul className="combo-list" role="listbox">
          {shown.map((c, i) => (
            <li key={c} role="option" aria-selected={i === hi} className={i === hi ? "combo-hi" : ""} onMouseDown={(e) => { e.preventDefault(); pick(c); }} onMouseEnter={() => setHi(i)}>{c}</li>
          ))}
          {q && !exact && <li className="combo-use" onMouseDown={(e) => { e.preventDefault(); setOpen(false); }}>Use "{value.trim()}" as typed</li>}
        </ul>
      )}
    </div>
  );
}

// For students who already have applications going: add each one at the stage it is at, and Opportune plans what comes next.
// Nothing is searched.
export default function ImportApp({ onAdded, onClose }) {
  const { meta } = useMeta();
  const [form, setForm] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState([]);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const when = WHEN[form.stage];

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const body = { ...form, duration_minutes: form.duration_minutes ? Number(form.duration_minutes) : null };
      if (form.stage !== "to_apply") body.deadline = "";
      if (!when) body.when = "";
      const app = await api.importApplication(body);
      const planned = (app.blocks || []).filter((b) => b.status === "planned").length;
      setDone((d) => [{ id: app.id, text: `${app.company} added as ${STAGES.find(([s]) => s === app.stage)?.[1].toLowerCase()}. ${planned ? `${planned} ${planned === 1 ? "block" : "blocks"} planned in your calendar.` : "Nothing needed booking."}${(app.warnings || []).length ? " " + app.warnings.join(" ") : ""}` }, ...d]);
      onAdded && onAdded(app);
      // keep the stage and type so several companies at the same point can be added quickly
      setForm((f) => ({ ...EMPTY, kind: f.kind, stage: f.stage }));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="form-card wide import-card" aria-label="Add an application you already have">
      <div className="import-top">
        <div>
          <h2>Add an application you already have</h2>
          <p className="muted">Already applying somewhere? Add it at the stage it is at. Nothing is searched: Opportune plans what comes next in your calendar and your Personal Assistant Agent looks after it from there.</p>
        </div>
        <button type="button" className="link-btn" onClick={onClose}>Close</button>
      </div>

      <form onSubmit={submit} className="import-form">
        <div className="grid-2">
          <label className="field">Company
            <CompanyPicker value={form.company} onChange={(v) => setForm((f) => ({ ...f, company: v }))} list={meta?.companies} />
            <small className="muted">Not in the list? Type its name.</small>
          </label>
          <label className="field">Type
            <select value={form.kind} onChange={set("kind")}>
              {TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </label>
          <label className="field">Where is it now?
            <select value={form.stage} onChange={set("stage")}>
              {STAGES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </label>

          {form.stage === "to_apply" && (
            <label className="field">Applications close on
              <input type="date" value={form.deadline} onChange={set("deadline")} required />
            </label>
          )}
          {when && (
            <label className="field">{when.label}
              <input type={when.type} value={form.when} onChange={set("when")} required />
            </label>
          )}
          {when && (
            <label className="field">{when.minutes}
              <input type="number" min="5" max="600" value={form.duration_minutes} onChange={set("duration_minutes")} />
            </label>
          )}
          {form.stage !== "to_apply" && (
            <label className="field">Date you applied (optional)
              <input type="date" value={form.applied_on} onChange={set("applied_on")} />
            </label>
          )}
          <label className="field">Role name (optional)
            <input value={form.title} onChange={set("title")} maxLength={120} placeholder={`e.g. ${form.kind === "spring week" ? "Spring Insight, Markets" : "Summer Internship, Quant"}`} />
          </label>
          <label className="field">Link to your application (optional)
            <input type="url" value={form.url} onChange={set("url")} maxLength={500} placeholder="https://…" />
          </label>
        </div>
        <label className="field">Notes (optional)
          <input value={form.note} onChange={set("note")} maxLength={200} placeholder="Anything to remember, e.g. a referral or who contacted you" />
        </label>

        {error && <p className="notice notice-err" role="alert">{error}</p>}
        <div className="stage-actions">
          <button className="pill pill-solid" disabled={busy || !form.company.trim()}>{busy ? "Adding and planning…" : "Add and plan it"}</button>
          <button type="button" className="pill" onClick={onClose} disabled={busy}>Done</button>
        </div>
      </form>

      {done.length > 0 && (
        <ul className="import-done" aria-live="polite">
          {done.map((d) => <li key={d.id}>✓ {d.text}</li>)}
        </ul>
      )}
    </section>
  );
}
