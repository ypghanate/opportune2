import React, { useState } from "react";
import { api } from "./api.js";
import { useMeta } from "./meta.js";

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
          <p className="muted">Already applying somewhere? Add it at the stage it is at. Nothing is searched: Opportune plans what comes next in your calendar and your Planner Agent looks after it from there.</p>
        </div>
        <button type="button" className="link-btn" onClick={onClose}>Close</button>
      </div>

      <form onSubmit={submit} className="import-form">
        <div className="grid-2">
          <label className="field">Company
            <input list="company-options" value={form.company} onChange={set("company")} required maxLength={80}
              placeholder={meta ? "Start typing, then pick from the list" : "Loading…"} autoComplete="off" />
            <datalist id="company-options">
              {(meta?.companies || []).map((c) => <option key={c} value={c} />)}
            </datalist>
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
