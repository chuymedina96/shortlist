import { useEffect, useState } from "react";
import { api } from "./api";
import { ago } from "./ui";

const lines = (s) => s.split(/[\n,]/).map((x) => x.trim()).filter(Boolean);

export function Profile({ onSaved }) {
  const [p, setP] = useState(null);
  const [roles, setRoles] = useState("");
  const [skills, setSkills] = useState("");
  const [cities, setCities] = useState("");
  const [state, setState] = useState("");

  useEffect(() => {
    api.profile().then((x) => { setP(x); setRoles(x.target_roles.join("\n")); setSkills(x.skills.join(", ")); setCities((x.target_cities || []).join(", ")); });
  }, []);
  if (!p) return <p className="muted">Loading…</p>;
  const set = (k, v) => setP({ ...p, [k]: v });

  const save = async (e) => {
    e.preventDefault();
    setState("saving");
    try {
      const x = await api.saveProfile({ ...p, target_roles: lines(roles), skills: lines(skills), target_cities: lines(cities),
        years_experience: Number(p.years_experience) || 0, min_salary: Number(p.min_salary) || 0,
        target_salary: Number(p.target_salary) || 0 });
      setP(x);
      setState("saved");
      setTimeout(() => onSaved?.(), 12000); // the board re-sorts in the background
    } catch (err) {
      setState(err.message);
    }
  };

  return (
    <form className="profile" onSubmit={save}>
      <div className="form-head">
        <div>
          <h1>Your profile</h1>
          <p className="lede">Everything here is what jobs get scored against. Change your target roles or skills and the board re-sorts.</p>
        </div>
        <div className="save-bar">
          {state === "saved" && <span className="ok">Saved. The board re-sorts in about 10 seconds.</span>}
          {state && !["saved", "saving"].includes(state) && <span className="error">{state}</span>}
          <button className="btn" disabled={state === "saving"}>{state === "saving" ? "Saving…" : "Save"}</button>
        </div>
      </div>
      <div className="grid2">
        <label>Name<input value={p.name} onChange={(e) => set("name", e.target.value)} /></label>
        <label>Headline<input value={p.headline} onChange={(e) => set("headline", e.target.value)} /></label>
        <label>Kind of work <small>tech uses tool-by-tool matching and adds support, analyst and IT roles</small>
          <select value={p.kind} onChange={(e) => set("kind", e.target.value)}>
            <option value="tech">Tech: software, IT, DevOps, data</option>
            <option value="general">Any other field</option>
          </select>
        </label>
        <label>Target roles <small>one per line</small><textarea rows={8} value={roles} onChange={(e) => setRoles(e.target.value)} /></label>
        <label>Skills <small>comma separated; used for the keyword match</small><textarea rows={8} value={skills} onChange={(e) => setSkills(e.target.value)} /></label>
        <label>Years of experience<input type="number" min="0" max="40" value={p.years_experience} onChange={(e) => set("years_experience", e.target.value)} /></label>
        <label>Pay you're aiming for (yearly, USD) <small>"In my range" shows jobs paying up to 25% above this</small><input type="number" min="0" step="5000" value={p.target_salary} onChange={(e) => set("target_salary", e.target.value)} /></label>
        <label>Lowest pay you'd take (yearly, USD) <small>jobs listing less sink to the bottom; 0 = no floor</small><input type="number" min="0" step="5000" value={p.min_salary} onChange={(e) => set("min_salary", e.target.value)} /></label>
        <label>Home city <small>ranks first</small><input value={p.home_city} onChange={(e) => set("home_city", e.target.value)} /></label>
        <label>Other cities you'd work in <small>comma separated</small><input value={cities} onChange={(e) => setCities(e.target.value)} placeholder="New York, Los Angeles" /></label>
        <div className="checks">
          <label><input type="checkbox" checked={p.remote_ok} onChange={(e) => set("remote_ok", e.target.checked)} /> Remote is fine</label>
          <label className="sub-check"><input type="checkbox" checked={(p.open_regions || []).includes("Latin America")} disabled={!p.remote_ok}
            onChange={(e) => set("open_regions", e.target.checked ? [...(p.open_regions || []), "Latin America"] : (p.open_regions || []).filter((r) => r !== "Latin America"))} /> Include remote jobs in Latin America</label>
          <label className="sub">Other remote jobs
            <select value={p.remote_scope} onChange={(e) => set("remote_scope", e.target.value)} disabled={!p.remote_ok}>
              <option value="global">Show all, even ones only for residents of other countries (ranked low)</option>
              <option value="us">Only ones open to the US (and LATAM if checked)</option>
            </select>
          </label>
          <label><input type="checkbox" checked={p.hybrid_ok} onChange={(e) => set("hybrid_ok", e.target.checked)} /> Hybrid or onsite near home is fine</label>
        </div>
      </div>
      <label>Resume <small>plain text; Claude reads this for every score and apply kit</small>
        <textarea className="mono" rows={18} value={p.resume_text} onChange={(e) => set("resume_text", e.target.value)} />
      </label>
      <label>Notes for Claude <small>what the resume doesn't say: recent projects, gaps, what you want, deal-breakers</small>
        <textarea rows={8} value={p.notes} onChange={(e) => set("notes", e.target.value)} />
      </label>
    </form>
  );
}

export function Sources({ onChanged }) {
  const [rows, setRows] = useState(null);
  const [url, setUrl] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [job, setJob] = useState({ url: "", company: "", title: "", location: "", description: "" });
  const [jobMsg, setJobMsg] = useState("");

  const load = () => api.sources().then(setRows);
  useEffect(() => { load(); }, []);

  const add = async (e) => {
    e.preventDefault();
    setBusy(true); setMsg("");
    try {
      const s = await api.addSource(url);
      setMsg(`Added ${s.name}: ${s.last_count} open jobs.`);
      setUrl("");
      load(); onChanged?.();
    } catch (err) { setMsg(err.message); } finally { setBusy(false); }
  };

  const addJob = async (e) => {
    e.preventDefault();
    setJobMsg("Adding…");
    try {
      const j = await api.addJob(job);
      setJobMsg(`Added. ${j.ai_score != null ? `Claude scored it ${j.ai_score} (${j.ai_tier}).` : "Keyword-scored."} It's on your board.`);
      setJob({ url: "", company: "", title: "", location: "", description: "" });
      onChanged?.();
    } catch (err) { setJobMsg(err.message); }
  };

  const toggle = async (s) => { await api.toggleSource(s.id, !s.enabled); load(); };

  return (
    <div className="sources">
      <div className="two-up">
        <form className="box" onSubmit={add}>
          <h3>Watch another company</h3>
          <p className="muted">Paste their careers board link. Works for any company on Greenhouse, Lever, Ashby or Workable (most tech companies are). Look for links like <code>boards.greenhouse.io/name</code>, <code>jobs.lever.co/name</code>, <code>jobs.ashbyhq.com/name</code> or <code>apply.workable.com/name</code>. Shortlist also finds new boards on its own from links inside other postings.</p>
          <div className="inline">
            <input placeholder="https://jobs.ashbyhq.com/linear" value={url} onChange={(e) => setUrl(e.target.value)} />
            <button className="btn" disabled={busy || !url}>{busy ? "Reading…" : "Add"}</button>
          </div>
          {msg && <p className="note">{msg}</p>}
        </form>

        <form className="box" onSubmit={addJob}>
          <h3>Add a job from LinkedIn, Indeed, anywhere</h3>
          <p className="muted">Those sites don't allow tools to pull their listings, so paste the ones you find. It gets scored like everything else.</p>
          <input placeholder="Link to the posting" value={job.url} onChange={(e) => setJob({ ...job, url: e.target.value })} required />
          <div className="inline">
            <input placeholder="Company" value={job.company} onChange={(e) => setJob({ ...job, company: e.target.value })} required />
            <input placeholder="Job title" value={job.title} onChange={(e) => setJob({ ...job, title: e.target.value })} required />
          </div>
          <input placeholder="Location (e.g. Remote, Chicago hybrid)" value={job.location} onChange={(e) => setJob({ ...job, location: e.target.value })} />
          <textarea rows={5} placeholder="Paste the job description" value={job.description} onChange={(e) => setJob({ ...job, description: e.target.value })} />
          <div className="inline"><button className="btn">Add job</button>{jobMsg && <span className="note">{jobMsg}</span>}</div>
        </form>
      </div>

      <h3 className="section-title">Boards being watched</h3>
      {!rows ? <p className="muted">Loading…</p> : (
        <div className="table-wrap">
          <table>
            <thead><tr><th>Company / feed</th><th>Type</th><th className="num">Open</th><th className="num">Your matches</th><th>Checked</th><th></th></tr></thead>
            <tbody>
              {rows.filter((s) => s.kind !== "manual").map((s) => (
                <tr key={s.id} className={s.enabled ? "" : "off"}>
                  <td>
                    {s.name}
                    {s.discovered && <span className="chip"> found via a posting</span>}
                    {s.last_error && (s.last_error.startsWith("Needs a key")
                      ? <span className="dim small"> · needs a free key (see README)</span>
                      : <span className="error small" title={s.last_error}> · last check failed</span>)}
                  </td>
                  <td className="dim">{s.kind}</td>
                  <td className="num">{s.open_jobs}</td>
                  <td className="num"><strong>{s.matches || ""}</strong></td>
                  <td className="dim">{s.last_fetched_at ? ago(s.last_fetched_at) : "never"}</td>
                  <td><button className="btn-ghost btn-xs" onClick={() => toggle(s)}>{s.enabled ? "Pause" : "Resume"}</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="dim small">Remote listings from <a href="https://remotive.com" target="_blank" rel="noreferrer">Remotive</a> link back to Remotive. Hacker News listings come from the monthly "Who is hiring?" thread.</p>
    </div>
  );
}
