import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { Empty, Score, TierTag, TIERS, ago, pay } from "./ui";

export function JobRow({ job, onOpen }) {
  return (
    <button className="row" onClick={() => onOpen(job.id)}>
      <Score job={job} />
      <div className="row-main">
        <p className="row-title">{job.title}</p>
        <p className="row-meta">
          <strong>{job.company}</strong>
          <span>{job.location || "—"}</span>
          {job.remote && <span className="chip">Remote</span>}
          {pay(job) && <span className="chip chip-pay">{pay(job)}</span>}
        </p>
        {job.ai_summary && <p className="row-take">{job.ai_summary}</p>}
      </div>
      <div className="row-side">
        <TierTag tier={job.tier} />
        <span className="dim">{ago(job.posted_at || job.first_seen_at)}</span>
        {job.has_kit && <span className="chip chip-kit">kit ready</span>}
      </div>
    </button>
  );
}

export function Today({ stats, onOpen, version, go }) {
  const [picks, setPicks] = useState(null);
  useEffect(() => { api.today().then(setPicks).catch(() => setPicks([])); }, [version]);

  if (stats && !stats.profile_ready) {
    return <Empty title="Start with your profile">Paste your resume on the <button className="link" onClick={() => go("profile")}>Profile</button> page so jobs can be matched to you.</Empty>;
  }
  const p = stats?.pipeline || {};
  return (
    <div className="today">
      <section className="hero">
        <div>
          <p className="eyebrow">{new Date().toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" })}</p>
          <h1>Five worth your time today.</h1>
          <p className="lede">Two safe, two target, one reach, from different companies. Apply to these well before applying to anything else.</p>
        </div>
        {stats && (
          <dl className="stats">
            <div><dt>Matches</dt><dd>{stats.matches}</dd></div>
            <div><dt>Safe</dt><dd className="t-safe">{stats.tiers.safe}</dd></div>
            <div><dt>Target</dt><dd className="t-target">{stats.tiers.target}</dd></div>
            <div><dt>Reach</dt><dd className="t-reach">{stats.tiers.reach}</dd></div>
            <div><dt>Applied this week</dt><dd>{stats.applied_this_week}</dd></div>
            <div><dt>In play</dt><dd>{(p.applied || 0) + (p.interviewing || 0)}</dd></div>
          </dl>
        )}
      </section>

      {stats?.follow_ups_due > 0 && (
        <button className="banner" onClick={() => go("pipeline")}>
          {stats.follow_ups_due} application{stats.follow_ups_due > 1 ? "s are" : " is"} a week old with no answer. Time to follow up →
        </button>
      )}

      {picks === null ? <p className="muted">Loading…</p> : picks.length === 0 ? (
        <Empty title="Nothing picked yet">Press <strong>Refresh jobs</strong> at the top to pull the latest postings.</Empty>
      ) : (
        <ol className="picks">
          {picks.map((j) => (
            <li key={j.id}>
              <button className={`pick pick-${j.tier}`} onClick={() => onOpen(j.id)}>
                <div className="pick-top">
                  <TierTag tier={j.tier} />
                  <Score job={j} />
                </div>
                <h3>{j.title}</h3>
                <p className="pick-co">{j.company}</p>
                <p className="row-meta"><span>{j.location}</span>{pay(j) && <span className="chip chip-pay">{pay(j)}</span>}</p>
                {j.ai_summary ? <p className="pick-take">{j.ai_summary}</p> : <p className="pick-take dim">{TIERS[j.tier]?.hint}</p>}
                {j.ai_gaps?.[0] && <p className="pick-gap">Gap: {j.ai_gaps[0]}</p>}
              </button>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

const SORTS = [["", "Best fit"], ["newest", "Newest"], ["pay", "Highest pay"]];

export function Board({ stats, onOpen, version }) {
  const [f, setF] = useState({ tier: "all", q: "", remote: false, pay: false, ai: false, fresh: "", sort: "" });
  const [data, setData] = useState(null);
  const [page, setPage] = useState(1);
  const [q, setQ] = useState("");

  const load = useCallback(() => {
    const params = { tier: f.tier, page, sort: f.sort };
    if (f.q) params.q = f.q;
    if (f.remote) params.remote = 1;
    if (f.pay) params.pay = 1;
    if (f.ai) params.ai = 1;
    if (f.fresh) params.fresh = f.fresh;
    api.jobs(params).then(setData).catch(() => setData({ total: 0, results: [] }));
  }, [f, page]);

  useEffect(load, [load, version]);
  useEffect(() => { const t = setTimeout(() => { setF((x) => ({ ...x, q })); setPage(1); }, 300); return () => clearTimeout(t); }, [q]);
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setPage(1); };
  const pages = data ? Math.ceil(data.total / 30) : 0;

  return (
    <div className="board">
      <div className="filters">
        <div className="seg" role="tablist">
          {["all", "safe", "target", "reach"].map((t) => (
            <button key={t} role="tab" aria-selected={f.tier === t} className={f.tier === t ? `on on-${t}` : ""} onClick={() => set("tier", t)}>
              {t === "all" ? "All" : TIERS[t].label}
              {stats && t !== "all" && <span className="count">{stats.tiers[t]}</span>}
            </button>
          ))}
        </div>
        <input className="search" placeholder="Search title, company, tech…" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="toggles">
          <label><input type="checkbox" checked={f.remote} onChange={(e) => set("remote", e.target.checked)} /> Remote only</label>
          <label><input type="checkbox" checked={f.pay} onChange={(e) => set("pay", e.target.checked)} /> Shows pay</label>
          <label><input type="checkbox" checked={f.ai} onChange={(e) => set("ai", e.target.checked)} /> Read by Claude</label>
          <select value={f.fresh} onChange={(e) => set("fresh", e.target.value)} aria-label="Posted within">
            <option value="">Any date</option><option value="3">Last 3 days</option><option value="7">Last week</option><option value="30">Last month</option>
          </select>
          <select value={f.sort} onChange={(e) => set("sort", e.target.value)} aria-label="Sort">
            {SORTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </div>
      </div>
      {f.tier !== "all" && <p className="tier-hint">{TIERS[f.tier].hint}</p>}
      {!data ? <p className="muted">Loading…</p> : data.results.length === 0 ? (
        <Empty title="No jobs here">Loosen a filter, or press Refresh jobs.</Empty>
      ) : (
        <>
          <p className="dim count-line">{data.total.toLocaleString()} jobs</p>
          <div className="rows">{data.results.map((j) => <JobRow key={j.id} job={j} onOpen={onOpen} />)}</div>
          {pages > 1 && (
            <div className="pager">
              <button className="btn-ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>← Prev</button>
              <span className="dim">Page {page} of {pages}</span>
              <button className="btn-ghost" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next →</button>
            </div>
          )}
        </>
      )}
    </div>
  );
}

const COLUMNS = [["saved", "Saved"], ["applied", "Applied"], ["interviewing", "Interviewing"], ["offer", "Offer"], ["rejected", "Rejected"]];

export function Pipeline({ onOpen, version }) {
  const [data, setData] = useState(null);
  useEffect(() => { api.pipeline().then(setData); }, [version]);
  if (!data) return <p className="muted">Loading…</p>;
  const today = new Date().toISOString().slice(0, 10);
  const total = COLUMNS.reduce((n, [k]) => n + data[k].length, 0);
  if (!total) return <Empty title="Nothing tracked yet">Save a job or mark one as applied and it shows up here.</Empty>;
  return (
    <div className="pipeline">
      {COLUMNS.map(([k, label]) => (
        <section key={k} className={`col col-${k}`}>
          <h3>{label} <span className="count">{data[k].length}</span></h3>
          {data[k].map((j) => (
            <button key={j.id} className="card" onClick={() => onOpen(j.id)}>
              <p className="card-title">{j.title}</p>
              <p className="card-co">{j.company}</p>
              <p className="card-meta">
                <TierTag tier={j.tier} />
                {k === "applied" && j.follow_up_on && j.follow_up_on <= today
                  ? <span className="chip chip-due">follow up</span>
                  : <span className="dim">{ago(j.applied_at || j.status_changed_at)}</span>}
              </p>
            </button>
          ))}
        </section>
      ))}
    </div>
  );
}
