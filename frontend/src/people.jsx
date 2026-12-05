import { useEffect, useRef, useState } from "react";
import { api } from "./api";

export const initials = (name) => (name || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");

export function Avatar({ person, size = 36 }) {
  return (
    <span className="avatar" style={{ "--av": person?.color || "var(--ink-3)", width: size, height: size, fontSize: size * 0.4 }}
      aria-hidden="true">{initials(person?.name)}</span>
  );
}

/** "Who's looking?" Pick yourself, or add someone new. */
export function PersonPicker({ people, onPick, onAdd }) {
  return (
    <div className="picker">
      <h1>Who's looking today?</h1>
      <p className="lede">Everyone gets their own job matches and their own list of applications.</p>
      <div className="picker-grid">
        {people.map((p) => (
          <button key={p.id} className="person-card" onClick={() => onPick(p.id)}>
            <Avatar person={p} size={64} />
            <strong>{p.name}</strong>
            <span className="dim">{p.ready ? `${p.matches.toLocaleString()} matches · ${p.applied} applied` : "Not set up yet"}</span>
          </button>
        ))}
        <button className="person-card add" onClick={onAdd}>
          <span className="avatar add-av" aria-hidden="true">+</span>
          <strong>Add someone</strong>
          <span className="dim">Takes about 2 minutes</span>
        </button>
      </div>
    </div>
  );
}

const STEPS = ["About you", "Check it", "Your search"];

function Steps({ at }) {
  return (
    <ol className="steps" aria-label="Progress">
      {STEPS.map((s, i) => <li key={s} className={i === at ? "on" : i < at ? "done" : ""}><b>{i < at ? "✓" : i + 1}</b>{s}</li>)}
    </ol>
  );
}

function ChipInput({ values, onChange, placeholder, suggestions = [] }) {
  const [v, setV] = useState("");
  const add = (x) => {
    const t = x.trim();
    if (t && !values.some((y) => y.toLowerCase() === t.toLowerCase())) onChange([...values, t]);
    setV("");
  };
  const extra = suggestions.filter((s) => !values.some((y) => y.toLowerCase() === s.toLowerCase()));
  return (
    <div className="chip-input">
      <div className="chips">
        {values.map((x) => (
          <button type="button" key={x} className="achip" onClick={() => onChange(values.filter((y) => y !== x))} aria-label={`Remove ${x}`}>
            {x}<span aria-hidden="true">✕</span>
          </button>
        ))}
        <input value={v} placeholder={placeholder} onChange={(e) => setV(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" || e.key === ",") { e.preventDefault(); add(v); } }}
          onBlur={() => v && add(v)} />
      </div>
      {extra.length > 0 && (
        <p className="suggest"><span className="dim">Also try:</span>
          {extra.slice(0, 8).map((s) => <button type="button" key={s} className="fchip" onClick={() => add(s)}>+ {s}</button>)}</p>
      )}
    </div>
  );
}

/** Upload a resume, check what we read, build the search. One step at a time. */
export function Onboarding({ person, onDone, onCancel }) {
  const [step, setStep] = useState(0);
  const [name, setName] = useState(person?.name || "");
  const [file, setFile] = useState(null);
  const [paste, setPaste] = useState("");
  const [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [payUnit, setPayUnit] = useState("year");
  const [result, setResult] = useState(null);
  const id = useRef(person?.id || null);

  const read = async (e) => {
    e.preventDefault();
    if (!name.trim()) return setErr("Add a first name so we know whose search this is.");
    if (!file && paste.trim().length < 80) return setErr("Upload a resume, or paste at least a few lines about your work.");
    setErr(""); setBusy("Reading your resume…");
    try {
      if (!id.current) id.current = (await api.addPerson({ name: name.trim() })).id;
      else await api.updatePerson(id.current, { name: name.trim() });
      const d = await api.readResume(id.current, file, paste);
      setDraft(d);
      setPayUnit(d.min_salary && d.min_salary < 1000 ? "hour" : "year");
      setStep(1);
    } catch (x) { setErr(x.message); } finally { setBusy(""); }
  };

  const build = async (e) => {
    e.preventDefault();
    if (!draft.target_roles.length) return setErr("Add at least one kind of job you want.");
    setErr(""); setBusy("Saving…");
    const yearly = (n) => (payUnit === "hour" ? Math.round((Number(n) || 0) * 2080) : Number(n) || 0);
    try {
      await api.saveProfile({ ...draft, min_salary: yearly(draft.min_pay), target_salary: yearly(draft.target_pay),
        years_experience: Number(draft.years_experience) || 0 }, id.current);
      setStep(2); setBusy("");
      // The search runs in the background; check back until it's done.
      for (let i = 0; i < 120; i++) {
        await new Promise((r) => setTimeout(r, 1500));
        const p = await api.person(id.current);
        if (!p.scoring) { setResult(p); break; }
      }
    } catch (x) { setErr(x.message); setBusy(""); }
  };

  const set = (k, v) => setDraft((d) => ({ ...d, [k]: v }));

  return (
    <div className="onboard">
      <button className="link back" onClick={onCancel}>← Back</button>
      <Steps at={step} />

      {step === 0 && (
        <form className="ob-card" onSubmit={read}>
          <h1>Let's find you a job.</h1>
          <p className="lede">Share your resume and we'll set up a search that fits you. You can change anything after.</p>
          <label className="big-field"><span>First name</span>
            <input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Maria" autoFocus /></label>
          <label className={`drop ${file ? "has" : ""}`}>
            <input type="file" accept=".pdf,.docx,.txt,.md" onChange={(e) => setFile(e.target.files[0] || null)} />
            <strong>{file ? file.name : "Choose your resume"}</strong>
            <span className="dim">{file ? "Click to pick a different file" : "PDF, Word or text file"}</span>
          </label>
          <details className="paste">
            <summary>No resume? Paste or type about your work instead</summary>
            <textarea rows={7} value={paste} onChange={(e) => setPaste(e.target.value)}
              placeholder="Jobs you've had, what you did there, how long, and any skills or certificates." />
          </details>
          {err && <p className="error">{err}</p>}
          <button className="btn btn-lg" disabled={!!busy}>{busy || "Next →"}</button>
        </form>
      )}

      {step === 1 && draft && (
        <form className="ob-card" onSubmit={build}>
          <h1>Here's what we found.</h1>
          <p className="lede">Fix anything that's off. These decide which jobs {name} sees.</p>

          <section className="ob-q">
            <h3>What kinds of jobs?</h3>
            <p className="dim">Job titles you'd want. Type one and press Enter.</p>
            <ChipInput values={draft.target_roles} onChange={(v) => set("target_roles", v)} placeholder="Add a job title"
              suggestions={draft.suggested_roles || []} />
          </section>

          <section className="ob-q">
            <h3>Where?</h3>
            <div className="ob-row">
              <label className="field-inline"><span>Home city</span>
                <input value={draft.home_city} onChange={(e) => set("home_city", e.target.value)} /></label>
            </div>
            <label className="check"><input type="checkbox" checked={draft.hybrid_ok} onChange={(e) => set("hybrid_ok", e.target.checked)} />
              In person or hybrid, near home</label>
            <label className="check"><input type="checkbox" checked={draft.remote_ok} onChange={(e) => set("remote_ok", e.target.checked)} />
              Work from home (remote)</label>
          </section>

          <section className="ob-q">
            <h3>Pay</h3>
            <div className="seg small-seg" role="tablist" aria-label="Pay unit">
              {[["hour", "Per hour"], ["year", "Per year"]].map(([u, l]) => (
                <button type="button" key={u} role="tab" aria-selected={payUnit === u} className={payUnit === u ? "on" : ""} onClick={() => setPayUnit(u)}>{l}</button>
              ))}
            </div>
            <div className="ob-row">
              <label className="field-inline"><span>Lowest I'd take</span>
                <span className="money"><span>$</span><input inputMode="decimal" value={draft.min_pay ?? ""} onChange={(e) => set("min_pay", e.target.value)}
                  placeholder={payUnit === "hour" ? "20" : "45000"} /></span></label>
              <label className="field-inline"><span>What I'm hoping for</span>
                <span className="money"><span>$</span><input inputMode="decimal" value={draft.target_pay ?? ""} onChange={(e) => set("target_pay", e.target.value)}
                  placeholder={payUnit === "hour" ? "28" : "60000"} /></span></label>
            </div>
            <p className="dim">Jobs paying under your lowest number drop to the bottom.</p>
          </section>

          <section className="ob-q">
            <h3>Experience</h3>
            <label className="field-inline"><span>Years working in this kind of job</span>
              <input type="number" min="0" max="50" value={draft.years_experience} onChange={(e) => set("years_experience", e.target.value)} /></label>
          </section>

          <details className="ob-q">
            <summary><h3 className="inline">Skills we found ({draft.skills.length})</h3></summary>
            <ChipInput values={draft.skills} onChange={(v) => set("skills", v)} placeholder="Add a skill" />
          </details>

          {err && <p className="error">{err}</p>}
          <div className="ob-actions">
            <button type="button" className="btn-ghost" onClick={() => setStep(0)}>← Back</button>
            <button className="btn btn-lg" disabled={!!busy}>{busy || "Build my search →"}</button>
          </div>
        </form>
      )}

      {step === 2 && (
        <div className="ob-card center">
          {!result ? (
            <>
              <span className="spinner" aria-hidden="true" />
              <h1>Looking through every open job…</h1>
              <p className="lede">Checking tens of thousands of postings against what {name} wants. Usually under a minute.</p>
            </>
          ) : (
            <>
              <h1>{result.matches ? `${result.matches.toLocaleString()} jobs fit.` : "No matches yet."}</h1>
              <p className="lede">
                {result.matches
                  ? "They're sorted best first. Open one to see why it's a match, then apply on the company's site."
                  : "Try adding a few more job titles, or turn on remote work. We also add new jobs every day."}
              </p>
              <button className="btn btn-lg" onClick={() => onDone(id.current)}>{result.matches ? "See my jobs →" : "Change my search"}</button>
            </>
          )}
        </div>
      )}
    </div>
  );
}

/** Everyone using Shortlist. Stays null (loading) until the server answers; a failed request retries
 *  rather than looking like "nobody's set up yet", which would drop everyone into setup. */
export function usePeople() {
  const [people, setPeople] = useState(null);
  const timer = useRef(null);
  const load = () => api.people().then(setPeople).catch(() => {
    clearTimeout(timer.current);
    timer.current = setTimeout(load, 2000);
  });
  useEffect(() => { load(); return () => clearTimeout(timer.current); }, []);
  return [people, load];
}
