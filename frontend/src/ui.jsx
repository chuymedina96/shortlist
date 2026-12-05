import { useState } from "react";

export const TIERS = {
  safe: { label: "Safe", hint: "You meet almost everything it asks. Good odds of an interview." },
  target: { label: "Target", hint: "You meet most of it; one or two things are a stretch. Realistic." },
  reach: { label: "Reach", hint: "A level up, or a catch like location or clearance. Worth a shot if you love it." },
  skip: { label: "Skip", hint: "Not worth your time." },
};

export const REGIONS = [
  ["", "Anywhere"],
  ["home", "Chicago area"],
  ["city", "NY & LA"],
  ["remote-us", "Remote · US"],
  ["remote-world", "Remote · worldwide"],
  ["remote-latam", "Remote · Latin America"],
  ["remote-other", "Remote · other countries"],
];
const REGION_SHORT = { home: "Chicago area", city: "Your cities", "remote-us": "Remote US", "remote-world": "Remote worldwide",
  "remote-latam": "Remote LATAM", "remote-other": "Remote, other country" };

export function TierTag({ tier }) {
  if (!tier) return null;
  return <span className={`tier tier-${tier}`} title={TIERS[tier]?.hint}>{TIERS[tier]?.label || tier}</span>;
}

export function RegionTag({ region }) {
  return REGION_SHORT[region] ? <span className={`chip region-${region}`}>{REGION_SHORT[region]}</span> : null;
}

export function Score({ job, size = "md" }) {
  const ai = job.ai_score != null;
  return (
    <div className={`score score-${size} tier-ring-${job.tier}`}
      title={ai ? "Claude's estimate of your chance of an interview (0–100)" : "How well this job matches your profile (0–100)"}>
      <span className="score-num">{job.score}</span>
      <span className="score-by">{ai ? "Claude" : "match"}</span>
    </div>
  );
}

export function Notes({ notes, max }) {
  if (!notes?.length) return null;
  const list = max ? notes.slice(0, max) : notes;
  return (
    <ul className="notes">
      {list.map((n, i) => (
        <li key={i} className={n.startsWith("+") ? "good" : "bad"}>{n.slice(2)}</li>
      ))}
    </ul>
  );
}

export function ago(iso) {
  if (!iso) return "";
  const d = (Date.now() - new Date(iso)) / 864e5;
  if (d < 1) return "today";
  if (d < 2) return "yesterday";
  if (d < 30) return `${Math.floor(d)}d ago`;
  return `${Math.floor(d / 30)}mo ago`;
}

export function pay(job) {
  if (job.salary_min && job.salary_max) return `$${Math.round(job.salary_min / 1000)}k–$${Math.round(job.salary_max / 1000)}k`;
  return job.salary_text || "";
}

export function Copy({ text, label = "Copy" }) {
  const [done, setDone] = useState(false);
  const go = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setDone(true);
      setTimeout(() => setDone(false), 1400);
    } catch {
      /* clipboard blocked; the text is still selectable */
    }
  };
  return <button className="btn-ghost btn-xs" onClick={go}>{done ? "Copied" : label}</button>;
}

export function Empty({ title, children }) {
  return (
    <div className="empty">
      <p className="empty-title">{title}</p>
      {children && <div className="empty-body">{children}</div>}
    </div>
  );
}

// YYYY-MM-DD for the day an ISO timestamp falls on in your own time zone.
export function localDay(iso) {
  const d = new Date(iso);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

// Remembers a small per-browser preference (like whether the filter drawer is open). Never required to work.
export function useRemembered(key, initial) {
  const [v, setV] = useState(() => {
    try { const s = localStorage.getItem(key); return s == null ? initial : JSON.parse(s); } catch { return initial; }
  });
  const set = (x) => { setV(x); try { localStorage.setItem(key, JSON.stringify(x)); } catch { /* private mode */ } };
  return [v, set];
}

/** "Filters" toggle with a count of how many are on. The filters themselves live in a drawer below. */
export function FilterButton({ open, onToggle, active }) {
  return (
    <button className={`btn-ghost filter-btn ${open ? "is-open" : ""}`} onClick={onToggle} aria-expanded={open}>
      <span aria-hidden="true">☰</span> Filters{active > 0 && <span className="badge">{active}</span>}
      <span className="caret" aria-hidden="true">{open ? "▴" : "▾"}</span>
    </button>
  );
}

/** The filters you have on, as small chips you can remove one at a time. */
export function ActiveChips({ items, onClear }) {
  if (!items.length) return null;
  return (
    <div className="active-chips">
      {items.map(({ key, label, clear }) => (
        <button key={key} className="achip" onClick={clear} aria-label={`Remove filter ${label}`}>{label}<span aria-hidden="true">✕</span></button>
      ))}
      {items.length > 1 && <button className="link small" onClick={onClear}>Clear all</button>}
    </div>
  );
}
