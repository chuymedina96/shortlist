import { useState } from "react";

export const TIERS = {
  safe: { label: "Safe", hint: "You meet nearly everything. Likely interview." },
  target: { label: "Target", hint: "Realistic, with a stretch or two." },
  reach: { label: "Reach", hint: "A level up. Worth one well-aimed shot." },
  skip: { label: "Skip", hint: "Not worth the hours." },
};

export function TierTag({ tier }) {
  if (!tier) return null;
  return <span className={`tier tier-${tier}`}>{TIERS[tier]?.label || tier}</span>;
}

export function Score({ job, size = "md" }) {
  const ai = job.ai_score != null;
  return (
    <div className={`score score-${size} tier-ring-${job.tier}`} title={ai ? "Claude's estimate of your interview chance" : "Keyword match (Claude hasn't read it yet)"}>
      <span className="score-num">{job.score}</span>
      <span className="score-by">{ai ? "AI" : "kw"}</span>
    </div>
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
