import { useEffect, useState } from "react";
import { api } from "./api";
import { Copy, Notes, RegionTag, Score, TierTag, TIERS, ago, pay } from "./ui";

const STATUSES = [
  ["new", "New"], ["saved", "Saved"], ["applied", "Applied"], ["interviewing", "Interviewing"],
  ["offer", "Offer"], ["rejected", "Rejected"], ["hidden", "Hidden"],
];

function List({ items, className }) {
  if (!items?.length) return null;
  return <ul className={className}>{items.map((x, i) => <li key={i}>{x}</li>)}</ul>;
}

function Kit({ kit }) {
  const bullets = (kit.resume_bullets || []).map((b) => `• ${b.bullet}`).join("\n");
  return (
    <div className="kit">
      <p className="kit-verdict">{kit.verdict}</p>

      <section>
        <header><h4>Resume summary</h4><Copy text={kit.resume_summary} /></header>
        <p className="prose">{kit.resume_summary}</p>
      </section>

      <section>
        <header><h4>Bullets for this job</h4><Copy text={bullets} label="Copy all" /></header>
        <ul className="bullets">
          {(kit.resume_bullets || []).map((b, i) => (
            <li key={i}><span>{b.bullet}</span><small>from: {b.from}</small></li>
          ))}
        </ul>
      </section>

      <section>
        <header><h4>Cover letter</h4><Copy text={kit.cover_letter} /></header>
        <p className="prose pre">{kit.cover_letter}</p>
      </section>

      {kit.outreach && (
        <section className="outreach">
          <header><h4>Reach a human</h4><Copy text={kit.outreach.message} label="Copy note" /></header>
          <p className="muted">{kit.outreach.who}</p>
          <blockquote>{kit.outreach.message}</blockquote>
        </section>
      )}

      {kit.screening_answers?.length > 0 && (
        <section>
          <header><h4>Likely screening questions</h4></header>
          {kit.screening_answers.map((qa, i) => (
            <details key={i} className="qa">
              <summary>{qa.question}</summary>
              <p className="prose">{qa.answer}</p>
              <Copy text={qa.answer} />
            </details>
          ))}
        </section>
      )}

      <section>
        <header><h4>Prep before the interview</h4></header>
        <List items={kit.interview_prep} className="plain" />
      </section>

      {kit.careful?.length > 0 && (
        <section className="careful">
          <header><h4>Don't overclaim</h4></header>
          <List items={kit.careful} className="plain" />
        </section>
      )}
    </div>
  );
}

export default function JobPanel({ id, aiEnabled, onClose, onChanged }) {
  const [job, setJob] = useState(null);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [notes, setNotes] = useState("");
  const [showDesc, setShowDesc] = useState(false);

  useEffect(() => {
    setJob(null); setErr(""); setShowDesc(false);
    api.job(id).then((j) => { setJob(j); setNotes(j.notes || ""); }).catch((e) => setErr(e.message));
  }, [id]);

  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const run = async (label, fn) => {
    setBusy(label); setErr("");
    try {
      const j = await fn();
      setJob(j);
      onChanged?.(j);
    } catch (e) {
      setErr(e.message);
    } finally {
      setBusy("");
    }
  };

  const setStatus = (status) => run("status", () => api.updateJob(id, { status }));

  return (
    <div className="panel-wrap" onClick={onClose}>
      <aside className="panel" onClick={(e) => e.stopPropagation()} aria-label="Job details">
        <button className="panel-close" onClick={onClose} aria-label="Close">×</button>
        {!job && !err && <p className="muted pad">Loading…</p>}
        {err && !job && <p className="error pad">{err}</p>}
        {job && (
          <>
            <header className="panel-head">
              <Score job={job} size="lg" />
              <div className="panel-title">
                <p className="eyebrow">{job.company} · {job.source_name}</p>
                <h2>{job.title}</h2>
                <p className="meta">
                  {job.location || "Location not listed"}<RegionTag region={job.region} />
                  {pay(job) && <span className="chip chip-pay">{pay(job)}</span>}
                  {job.years_required != null && <span className="chip">asks {job.years_required}+ yrs</span>}
                  <span className="dim">posted {ago(job.posted_at || job.first_seen_at)}</span>
                </p>
              </div>
            </header>

            <div className="panel-actions">
              <a className="btn" href={job.url} target="_blank" rel="noreferrer">Open posting ↗</a>
              {job.status === "new" && <button className="btn-ghost" disabled={!!busy} onClick={() => setStatus("saved")}>Save</button>}
              {["new", "saved"].includes(job.status) && (
                <button className="btn-ghost" disabled={!!busy} onClick={() => setStatus("applied")}>I applied</button>
              )}
              <select value={job.status} onChange={(e) => setStatus(e.target.value)} disabled={!!busy} aria-label="Status">
                {STATUSES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
              {job.status !== "hidden" && (
                <button className="btn-ghost danger" disabled={!!busy} onClick={() => setStatus("hidden")}>Not for me</button>
              )}
            </div>
            {!job.is_open && <p className="warn">This posting has come down from the company's board.</p>}
            {job.status === "applied" && job.follow_up_on && (
              <p className="note">Applied {ago(job.applied_at)}. Follow up on {new Date(job.follow_up_on + "T12:00").toLocaleDateString(undefined, { month: "short", day: "numeric" })} if you haven't heard back.</p>
            )}
            {err && <p className="error">{err}</p>}

            <section className="why">
              <header><h3>Why it's ranked here</h3><TierTag tier={job.quick_tier} /></header>
              <p className="muted small">{TIERS[job.quick_tier]?.hint}</p>
              <Notes notes={job.quick_notes} />
            </section>

            <section className="take">
              <header>
                <h3>Claude's read</h3>
                {job.tier && <TierTag tier={job.tier} />}
                {aiEnabled && (
                  <button className="btn-ghost btn-xs" disabled={!!busy} onClick={() => run("score", () => api.scoreJob(id))}>
                    {busy === "score" ? "Reading…" : job.ai_scored_at ? "Re-read" : "Have Claude read it"}
                  </button>
                )}
              </header>
              {job.ai_summary ? (
                <>
                  <p className="prose">{job.ai_summary}</p>
                  <div className="take-grid">
                    {job.ai_reasons?.length > 0 && <div><h5>Why it fits</h5><List items={job.ai_reasons} className="plus" /></div>}
                    {job.ai_gaps?.length > 0 && <div><h5>Gaps</h5><List items={job.ai_gaps} className="minus" /></div>}
                  </div>
                  {job.ai_red_flags?.length > 0 && <div className="flags"><h5>Watch out</h5><List items={job.ai_red_flags} className="plain" /></div>}
                  {job.ai_keywords?.length > 0 && (
                    <p className="keywords">Use these words: {job.ai_keywords.map((k) => <span key={k} className="chip">{k}</span>)}</p>
                  )}
                </>
              ) : (
                <p className="muted">
                  {aiEnabled ? "Claude hasn't read this one yet. It reads your top matches after each refresh, or press the button."
                    : "Off. Add an Anthropic API key (see README) and Claude will read each posting like a recruiter: your real chances, gaps and red flags."}
                </p>
              )}
            </section>

            <section className="kit-wrap">
              <header>
                <h3>Apply kit</h3>
                {aiEnabled && (
                  <button className="btn" disabled={!!busy} onClick={() => run("kit", () => api.buildKit(id))}>
                    {busy === "kit" ? "Writing… (about a minute)" : job.kit_made_at ? "Rewrite" : "Write my apply kit"}
                  </button>
                )}
              </header>
              {job.has_kit ? <Kit kit={job.kit} /> : (
                <p className="muted">
                  Summary and bullets aimed at this posting, a short cover letter, a note to send the hiring manager,
                  answers to screening questions, and what to prep. Built only from what's on your resume.
                </p>
              )}
            </section>

            <section>
              <h3>Notes</h3>
              <textarea rows={3} value={notes} onChange={(e) => setNotes(e.target.value)}
                onBlur={() => notes !== (job.notes || "") && run("notes", () => api.updateJob(id, { notes }))}
                placeholder="Referral? Recruiter's name? Salary they quoted?" />
            </section>

            <section>
              <button className="link" onClick={() => setShowDesc(!showDesc)}>
                {showDesc ? "Hide" : "Show"} full posting
              </button>
              {showDesc && <div className="desc">{job.description || "No description in the feed. Open the posting."}</div>}
            </section>
          </>
        )}
      </aside>
    </div>
  );
}
