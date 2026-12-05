import { useEffect, useMemo, useState } from "react";
import { api } from "./api";
import { ActiveChips, Empty, FilterButton, TierTag, localDay, useRemembered } from "./ui";
import { Pipeline } from "./pages";

const PERIODS = [["today", "Today"], ["this_week", "This week"], ["last_week", "Last week"], ["30d", "30 days"], ["all", "All time"]];
const STATUS = [["", "All"], ["applied", "Waiting"], ["interviewing", "Interviewing"], ["offer", "Offer"], ["rejected", "Rejected"]];
const VIA = [["", "Any"], ["greenhouse", "Greenhouse"], ["ashby", "Ashby"], ["lever", "Lever"], ["workday", "Workday"],
  ["smartrecruiters", "SmartRecruiters"], ["boards", "Job boards"], ["manual", "Added by hand"]];
const WHERE = [["", "Anywhere"], ["remote", "Remote"], ["chicago", "Chicago area"], ["other-city", "NY & LA"], ["other", "Other"]];
const FLAGS = [["", "Everything"], ["due", "Follow-up due"], ["quiet", "No answer in 14+ days"], ["heard", "Heard back"]];
const SORTS = [["", "Newest first"], ["oldest", "Oldest first"], ["company", "Company A–Z"]];
const VIA_LABEL = Object.fromEntries(VIA.filter(([v]) => v && v !== "boards").map(([v, l]) => [v, v === "manual" ? "by hand" : l]));
const STATUS_LABEL = { applied: "Waiting", interviewing: "Interviewing", offer: "Offer", rejected: "Rejected" };
const BLANK = { period: "this_week", week: "", from: "", to: "", status: "", via: "", where: "", flag: "", sort: "" };
const KEY = "shortlist.applications.filters";

const fmt = (iso, opts) => new Date(`${iso}T12:00`).toLocaleDateString(undefined, opts);
const short = (iso) => fmt(iso, { month: "short", day: "numeric" });

function loadSaved() {
  // Only the "what" filters carry over between visits; the time window always starts fresh at "This week".
  try {
    const { status = "", via = "", where = "", flag = "", sort = "" } = JSON.parse(localStorage.getItem(KEY) || "{}");
    return { ...BLANK, status, via, where, flag, sort };
  } catch { return BLANK; }
}

/** Applications per week: one bar per Monday-start week; click a bar to look at that week. */
function WeekChart({ weeks: all, selected, onPick, filtered }) {
  const [hover, setHover] = useState(null);
  const firstUsed = all.findIndex((w) => w.count > 0);
  const weeks = firstUsed < 0 ? all.slice(-6) : all.slice(Math.min(firstUsed, all.length - 6));
  const max = Math.max(1, ...weeks.map((w) => w.count));
  const tracked = firstUsed < 0 ? [] : all.slice(firstUsed);
  const avg = tracked.length ? tracked.reduce((n, w) => n + w.count, 0) / tracked.length : 0;
  const shown = hover ?? weeks.findIndex((w) => w.start === selected);
  return (
    <figure className="weekchart">
      <figcaption>
        <span className="filter-label">Applications per week</span>
        <span className="dim">{filtered ? "matching your filters · " : ""}average {avg.toFixed(1)} a week · click a week to see it</span>
      </figcaption>
      <div className="wc-plot" role="list" onMouseLeave={() => setHover(null)}>
        <span className="wc-avg" style={{ bottom: `${(avg / max) * 100}%` }} aria-hidden="true" />
        {weeks.map((w, i) => {
          const on = w.start === selected;
          return (
            <button key={w.start} role="listitem" className={`wc-col ${on ? "on" : ""}`} onClick={() => onPick(on ? "" : w.start)}
              onMouseEnter={() => setHover(i)} onFocus={() => setHover(i)} onBlur={() => setHover(null)}
              aria-pressed={on} aria-label={`Week of ${short(w.start)}: ${w.count} applications, ${w.heard} heard back`}>
              <span className="wc-val">{on || i === hover ? w.count : ""}</span>
              <span className="wc-bar" style={{ height: w.count ? `max(4px, ${(w.count / max) * 82}%)` : 0 }} />
            </button>
          );
        })}
      </div>
      <div className="wc-axis" aria-hidden="true">
        {weeks.map((w, i) => <span key={w.start}>{weeks.length <= 8 || i % 2 === (weeks.length - 1) % 2 ? short(w.start) : ""}</span>)}
      </div>
      {shown >= 0 && weeks[shown] && (
        <p className="wc-tip">
          <strong>{short(weeks[shown].start)} – {short(weeks[shown].end)}</strong>
          {" · "}{weeks[shown].count} sent{weeks[shown].count ? ` · ${weeks[shown].heard} heard back` : ""}
        </p>
      )}
    </figure>
  );
}

/** One cell per day for short ranges, shaded by how many went out. */
function DayStrip({ days }) {
  if (!days.length || days.length > 31) return null;
  const max = Math.max(1, ...days.map((d) => d.count));
  const today = localDay(new Date().toISOString());
  return (
    <div className={`daystrip ${days.length > 7 ? "dense" : ""}`}>
      {days.map((d) => (
        <div key={d.day} className={`day ${d.day > today ? "future" : ""} ${d.day === today ? "is-today" : ""}`}
          title={`${fmt(d.day, { weekday: "long", month: "short", day: "numeric" })}: ${d.count} sent`}>
          <span className="day-name">{days.length > 7 ? fmt(d.day, { day: "numeric" }) : fmt(d.day, { weekday: "short" })}</span>
          <span className={`day-n ${d.count / max > 0.55 ? "hot" : ""}`} style={{ "--fill": d.count ? 0.18 + 0.82 * (d.count / max) : 0 }}>{d.day > today ? "" : d.count}</span>
        </div>
      ))}
    </div>
  );
}

function Delta({ now, before, label }) {
  if (before == null) return null;
  const diff = now - before;
  return <span className={`delta ${diff > 0 ? "up" : diff < 0 ? "down" : ""}`}>{diff > 0 ? "+" : ""}{diff} vs {label}</span>;
}

function Chips({ options, value, onPick, counts }) {
  return (
    <div className="chips">
      {options.map(([v, label]) => {
        const n = v ? counts?.[v] : null;
        if (v && counts && !n && value !== v) return null; // hide options with nothing in this period
        return (
          <button key={v} className={`fchip ${value === v ? "on" : ""}`} onClick={() => onPick(v)}>
            {label}{n != null && <span className="count">{n}</span>}
          </button>
        );
      })}
    </div>
  );
}

export function Applications({ onOpen, version }) {
  const [f, setF] = useState(loadSaved);
  const [q, setQ] = useState("");
  const [view, setView] = useRemembered("shortlist.applications.view", "date");
  const [drawer, setDrawer] = useRemembered("shortlist.applications.drawer", false);
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");

  useEffect(() => { try { localStorage.setItem(KEY, JSON.stringify(f)); } catch { /* private mode */ } }, [f]);

  useEffect(() => {
    const params = {};
    for (const [k, v] of Object.entries(f)) if (v) params[k] = v;
    if (f.week || f.from || f.to) delete params.period;
    if (q.trim()) params.q = q.trim();
    const t = setTimeout(() => {
      api.applications(params).then((d) => { setData(d); setErr(""); }).catch((e) => setErr(e.message));
    }, q ? 250 : 0);
    return () => clearTimeout(t);
  }, [f, q, version]);

  const set = (patch) => setF((x) => ({ ...x, ...patch }));
  const pickPeriod = (period) => set({ period, week: "", from: "", to: "" });
  const custom = f.from || f.to;

  const groups = useMemo(() => {
    if (!data || f.sort) return null;
    const out = [];
    for (const j of data.results) {
      const d = localDay(j.applied_at);
      if (!out.length || out[out.length - 1].day !== d) out.push({ day: d, jobs: [] });
      out[out.length - 1].jobs.push(j);
    }
    return out;
  }, [data, f.sort]);

  if (err && !data) return <p className="error">{err}</p>;
  if (!data) return <p className="muted">Loading…</p>;
  const s = data.summary;
  const prevLabel = f.week ? "the week before" : custom ? "the period before"
    : { today: "yesterday", this_week: "last week", last_week: "the week before", "7d": "the 7 days before",
      "30d": "the 30 days before", month: "last month" }[f.period] || "the period before";
  const rangeText = data.range.from && data.range.to && data.range.from !== data.range.to
    ? `${short(data.range.from)} – ${short(data.range.to)}` : data.range.from ? short(data.range.from) : "";

  const pick = (list, v) => (list.find(([k]) => k === v) || [, v])[1];
  const active = [
    custom && { key: "range", label: `${f.from ? short(f.from) : "Start"} – ${f.to ? short(f.to) : "today"}`, clear: () => set({ from: "", to: "" }) },
    f.status && { key: "status", label: pick(STATUS, f.status), clear: () => set({ status: "" }) },
    f.via && { key: "via", label: `via ${pick(VIA, f.via)}`, clear: () => set({ via: "" }) },
    f.where && { key: "where", label: pick(WHERE, f.where), clear: () => set({ where: "" }) },
    f.flag && { key: "flag", label: pick(FLAGS, f.flag), clear: () => set({ flag: "" }) },
    f.sort && { key: "sort", label: pick(SORTS, f.sort), clear: () => set({ sort: "" }) },
  ].filter(Boolean);
  const clearAll = () => set({ from: "", to: "", status: "", via: "", where: "", flag: "", sort: "" });
  const thisWeekSel = data.range.from && data.range.to &&
    new Date(`${data.range.to}T12:00`) - new Date(`${data.range.from}T12:00`) === 6 * 864e5 &&
    new Date(`${data.range.from}T12:00`).getDay() === 1 ? data.range.from : "";

  return (
    <div className="apps">
      <section className="apps-head">
        <div>
          <p className="eyebrow">{f.week ? rangeText : [data.range.label, rangeText].filter(Boolean).join(" · ")}</p>
          <h1><span className="big-n">{s.total}</span> application{s.total === 1 ? "" : "s"} sent</h1>
          <p className="lede">
            <Delta now={s.total} before={s.previous} label={prevLabel} />
            {data.streak > 1 && <span className="streak">{data.streak}-day streak</span>}
          </p>
        </div>
        <dl className="stats">
          <div><dt>Waiting</dt><dd>{s.waiting}</dd></div>
          <div><dt>Interviews</dt><dd>{s.interviewing + s.offer}</dd></div>
          <div title="Share of these applications that got any answer: interview, offer or rejection">
            <dt>Heard back</dt><dd>{s.heard_rate == null ? "–" : `${s.heard_rate}%`}</dd></div>
        </dl>
      </section>

      <section className="panel-card">
        <div className="period-row">
          <div className="seg" role="tablist" aria-label="Time period">
            {PERIODS.map(([p, label]) => (
              <button key={p} role="tab" aria-selected={!f.week && !custom && f.period === p}
                className={!f.week && !custom && f.period === p ? "on" : ""} onClick={() => pickPeriod(p)}>{label}</button>
            ))}
          </div>
          {f.week && <button className="achip" onClick={() => set({ week: "" })}>Week of {short(f.week)}<span aria-hidden="true">✕</span></button>}
        </div>
        <WeekChart weeks={data.weeks} selected={f.week || thisWeekSel}
          onPick={(week) => (week ? set({ week, from: "", to: "" }) : pickPeriod(f.period))} filtered={active.length > 0 || !!q} />
        {data.days.length <= 7 && <DayStrip days={data.days} />}
      </section>

      <div className="toolbar">
        <input className="search" placeholder="Search company, title or notes" value={q} onChange={(e) => setQ(e.target.value)} />
        <FilterButton open={drawer} onToggle={() => setDrawer(!drawer)} active={active.length} />
        <div className="seg" role="tablist" aria-label="View">
          <button role="tab" aria-selected={view === "date"} className={view === "date" ? "on" : ""} onClick={() => setView("date")}>By date</button>
          <button role="tab" aria-selected={view === "stage"} className={view === "stage" ? "on" : ""} onClick={() => setView("stage")}>By stage</button>
        </div>
      </div>

      {drawer && (
        <div className="drawer">
          <div className="field" role="group" aria-label="Status"><span>Status</span>
            <Chips options={STATUS} value={f.status} onPick={(status) => set({ status })} counts={data.facets.status} /></div>
          <div className="field" role="group" aria-label="Applied via"><span>Applied via</span>
            <Chips options={VIA} value={f.via} onPick={(via) => set({ via })} counts={data.facets.via} /></div>
          <div className="field" role="group" aria-label="Where"><span>Where</span>
            <Chips options={WHERE} value={f.where} onPick={(where) => set({ where })} counts={data.facets.where} /></div>
          <div className="drawer-grid">
            <label className="field"><span>Show</span>
              <select value={f.flag} onChange={(e) => set({ flag: e.target.value })}>
                {FLAGS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
            <label className="field"><span>Sort</span>
              <select value={f.sort} onChange={(e) => set({ sort: e.target.value })}>
                {SORTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
            <div className="field"><span>Custom dates</span>
              <span className="range">
                <input type="date" value={f.from} max={f.to || undefined} onChange={(e) => set({ from: e.target.value, week: "" })} aria-label="From date" />
                <span className="dim">to</span>
                <input type="date" value={f.to} min={f.from || undefined} onChange={(e) => set({ to: e.target.value, week: "" })} aria-label="To date" />
              </span></div>
          </div>
        </div>
      )}
      <ActiveChips items={active} onClear={clearAll} />
      <p className="dim count-line">{s.total} shown · {data.all_time} sent in total</p>

      {view === "stage" ? <Pipeline onOpen={onOpen} version={version} only={data.results} /> :
        data.results.length === 0 ? (
          <Empty title="Nothing sent in this window">Pick another week in the chart, or widen the filters.</Empty>
        ) : groups ? (
          <div className="daygroups">
            {groups.map((g) => (
              <section key={g.day}>
                <h3 className="day-head">{fmt(g.day, { weekday: "long", month: "long", day: "numeric" })}<span className="count">{g.jobs.length}</span></h3>
                <div className="rows">{g.jobs.map((j) => <AppRow key={j.id} job={j} onOpen={onOpen} />)}</div>
              </section>
            ))}
          </div>
        ) : (
          <div className="rows">{data.results.map((j) => <AppRow key={j.id} job={j} onOpen={onOpen} withDate />)}</div>
        )}
    </div>
  );
}

function AppRow({ job, onOpen, withDate }) {
  const today = localDay(new Date().toISOString());
  const due = job.status === "applied" && job.follow_up_on && job.follow_up_on <= today;
  return (
    <button className="row app-row" onClick={() => onOpen(job.id)}>
      <div className="row-main">
        <p className="row-title">{job.title}</p>
        <p className="row-meta"><strong>{job.company}</strong><span>{job.location || "Location not listed"}</span><TierTag tier={job.tier} /></p>
      </div>
      <div className="row-side">
        <span className={`stage stage-${job.status}`}>{STATUS_LABEL[job.status] || job.status}</span>
        {due && <span className="chip chip-due">follow up</span>}
        <span className="dim">
          {withDate && `${short(localDay(job.applied_at))} · `}
          {VIA_LABEL[job.source_kind] || "job board"}
        </span>
      </div>
    </button>
  );
}
