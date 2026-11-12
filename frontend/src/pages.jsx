import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { Empty, Notes, REGIONS, RegionTag, Score, TierTag, TIERS, ago, pay } from "./ui";

export function JobRow({ job, onOpen }) {
  return (
    <button className="row" onClick={() => onOpen(job.id)}>
      <Score job={job} />
      <div className="row-main">
        <p className="row-title">{job.title}</p>
        <p className="row-meta">
          <strong>{job.company}</strong>
          <span>{job.location || "Location not listed"}</span>
        </p>
        <p className="row-chips">
          <RegionTag region={job.region} />
          {pay(job) && <span className="chip chip-pay">{pay(job)}</span>}
          {job.has_kit && <span className="chip chip-kit">apply kit ready</span>}
        </p>
        {job.ai_summary ? <p className="row-take">{job.ai_summary}</p> : <Notes notes={job.quick_notes} max={3} />}
      </div>
      <div className="row-side">
        <TierTag tier={job.tier} />
        <span className="dim">{ago(job.posted_at || job.first_seen_at)}</span>
      </div>
    </button>
  );
}

function TierKey({ stats, onPick }) {
  return (
    <div className="tier-key">
      {["safe", "target", "reach"].map((t) => (
        <button key={t} className={`key key-${t}`} onClick={() => onPick(t)}>
          <span className="key-top"><TierTag tier={t} /><span className="key-n">{stats?.tiers?.[t]?.toLocaleString() ?? "–"}</span></span>
          <span className="key-hint">{TIERS[t].hint}</span>
          <span className="key-go">See all →</span>
        </button>
      ))}
    </div>
  );
}

export function Today({ stats, onOpen, version, go, openBoard }) {
  const [picks, setPicks] = useState(null);
  useEffect(() => { api.today().then(setPicks).catch(() => setPicks([])); }, [version]);

  if (stats && !stats.profile_ready) {
    return <Empty title="Start with your profile">Paste your resume on the <button className="link" onClick={() => go("profile")}>My profile</button> page so jobs can be matched to you.</Empty>;
  }
  const p = stats?.pipeline || {};
  return (
    <div className="today">
      <section className="hero">
        <div>
          <p className="eyebrow">{new Date().toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" })}</p>
          <h1>Today's five.</h1>
          <p className="lede">The best matches out of {stats?.matches?.toLocaleString() ?? "…"} jobs that fit your roles and locations: two Safe, two Target, one Reach, all different companies.</p>
        </div>
        {stats && (
          <dl className="stats">
            <div><dt>Applied this week</dt><dd>{stats.applied_this_week}</dd></div>
            <div><dt>Waiting to hear</dt><dd>{p.applied || 0}</dd></div>
            <div><dt>Interviews</dt><dd>{p.interviewing || 0}</dd></div>
          </dl>
        )}
      </section>

      <ol className="how">
        <li><b>1</b><span>Open a job and read why it's ranked there.</span></li>
        <li><b>2</b><span>Apply on the company's own site with <strong>Open posting ↗</strong>.</span></li>
        <li><b>3</b><span>Come back and press <strong>I applied</strong>. You'll get a follow-up reminder in a week.</span></li>
      </ol>

      {stats?.follow_ups_due > 0 && (
        <button className="banner" onClick={() => go("pipeline")}>
          {stats.follow_ups_due} application{stats.follow_ups_due > 1 ? "s are" : " is"} a week old with no answer. Time to follow up →
        </button>
      )}

      {picks === null ? <p className="muted">Loading…</p> : picks.length === 0 ? (
        <Empty title="Nothing picked yet">Press <strong>Get new jobs</strong> at the top to pull the latest postings.</Empty>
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
                <p className="row-chips"><RegionTag region={j.region} />{pay(j) && <span className="chip chip-pay">{pay(j)}</span>}</p>
                {j.ai_summary ? <p className="pick-take">{j.ai_summary}</p> : <Notes notes={j.quick_notes} max={4} />}
              </button>
            </li>
          ))}
        </ol>
      )}

      <h2 className="section-title">What the labels mean</h2>
      <TierKey stats={stats} onPick={(tier) => openBoard({ tier })} />
    </div>
  );
}

const SORTS = [["", "Best match first"], ["newest", "Newest first"], ["pay", "Highest pay first"]];
const BLANK = { tier: "all", q: "", region: "", pay: "", fresh: "", sort: "" };

export function Board({ stats, onOpen, version, preset }) {
  const [f, setF] = useState({ ...BLANK, ...preset });
  const [data, setData] = useState(null);
  const [page, setPage] = useState(1);
  const [q, setQ] = useState("");

  useEffect(() => { if (preset) { setF({ ...BLANK, ...preset }); setPage(1); } }, [preset]);

  const load = useCallback(() => {
    const params = { tier: f.tier, page, sort: f.sort };
    for (const key of ["q", "region", "pay", "fresh"]) if (f[key]) params[key] = f[key];
    api.jobs(params).then(setData).catch(() => setData({ total: 0, results: [] }));
  }, [f, page]);

  useEffect(load, [load, version]);
  useEffect(() => { const t = setTimeout(() => { setF((x) => (x.q === q ? x : { ...x, q })); setPage(1); }, 300); return () => clearTimeout(t); }, [q]);
  const set = (key, v) => { setF((x) => ({ ...x, [key]: v })); setPage(1); };
  const pages = data ? Math.ceil(data.total / 30) : 0;
  const regionCount = (r) => {
    const n = stats?.regions || {};
    return r ? n[r] : Object.values(n).reduce((a, b) => a + b, 0);
  };
  const changed = JSON.stringify({ ...f, q: "" }) !== JSON.stringify({ ...BLANK }) || q;

  return (
    <div className="board">
      <div className="filters">
        <div className="filter-row">
          <span className="filter-label">How hard</span>
          <div className="seg" role="tablist">
            {["all", "safe", "target", "reach"].map((t) => (
              <button key={t} role="tab" aria-selected={f.tier === t} className={f.tier === t ? `on on-${t}` : ""} onClick={() => set("tier", t)}>
                {t === "all" ? "All" : TIERS[t].label}
                {stats && t !== "all" && <span className="count">{stats.tiers[t].toLocaleString()}</span>}
              </button>
            ))}
          </div>
        </div>
        <div className="filter-row">
          <span className="filter-label">Where</span>
          <div className="chips">
            {REGIONS.map(([r, label]) => (
              <button key={r} className={`fchip ${f.region === r ? "on" : ""}`} onClick={() => set("region", r)}>
                {label}{stats?.regions && <span className="count">{(regionCount(r) || 0).toLocaleString()}</span>}
              </button>
            ))}
          </div>
        </div>
        <div className="filter-row">
          <span className="filter-label">Pay</span>
          <div className="chips">
            {[["", "Any"], ["1", "Shows pay"], ["fits", `In my range`]].map(([v, label]) => (
              <button key={v} className={`fchip ${f.pay === v ? "on" : ""}`} onClick={() => set("pay", v)}>{label}</button>
            ))}
          </div>
          <span className="filter-label">Posted</span>
          <select value={f.fresh} onChange={(e) => set("fresh", e.target.value)} aria-label="Posted within">
            <option value="">Any time</option><option value="3">Last 3 days</option><option value="7">Last week</option><option value="30">Last month</option>
          </select>
          <select value={f.sort} onChange={(e) => set("sort", e.target.value)} aria-label="Sort">
            {SORTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </div>
        <div className="filter-row">
          <input className="search" placeholder="Search a title, company or tool (e.g. Terraform)" value={q} onChange={(e) => setQ(e.target.value)} />
          {changed && <button className="link" onClick={() => { setF(BLANK); setQ(""); setPage(1); }}>Clear filters</button>}
        </div>
      </div>
      {f.tier !== "all" && <p className="tier-hint"><TierTag tier={f.tier} /> {TIERS[f.tier].hint}</p>}
      {!data ? <p className="muted">Loading…</p> : data.results.length === 0 ? (
        <Empty title="No jobs match these filters">Try another filter, or press Get new jobs.</Empty>
      ) : (
        <>
          <p className="dim count-line">{data.total.toLocaleString()} jobs · click one to see why it's ranked there</p>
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
