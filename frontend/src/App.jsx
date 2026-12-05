import { useCallback, useEffect, useRef, useState } from "react";
import { api, currentPerson, setCurrentPerson } from "./api";
import { Avatar, Onboarding, PersonPicker, usePeople } from "./people";
import JobPanel from "./JobPanel";
import { Applications } from "./applications";
import { Board, Today } from "./pages";
import { Profile, Sources } from "./settings";
import { ago } from "./ui";

const TABS = [["today", "Today"], ["board", "All matches"], ["pipeline", "My applications"], ["sources", "Job sources"], ["profile", "My profile"]];
const STAGE = { starting: "Starting", fetching: "Reading job boards", discovering: "Finding more companies", scoring: "Ranking", ai: "Claude is reading", done: "Done", failed: "Failed" };

function useHashTab() {
  const read = () => (TABS.some(([k]) => k === location.hash.slice(1)) ? location.hash.slice(1) : "today");
  const [tab, setTab] = useState(read);
  useEffect(() => {
    const on = () => setTab(read());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return [tab, (t) => { location.hash = t; }];
}

export default function App() {
  const [people, reloadPeople] = usePeople();
  const [me, setMe] = useState(currentPerson);
  const [screen, setScreen] = useState("app"); // app | pick | onboard
  const [setupFor, setSetupFor] = useState(null);
  // One person set up and nobody picked yet: no need to ask who's looking. (Only when nobody's picked:
  // someone just added isn't in the list until it reloads, and must not be swapped back to the owner.)
  useEffect(() => {
    if (me == null && people?.length === 1 && people[0].ready) { setCurrentPerson(people[0].id); setMe(people[0].id); }
  }, [people, me]);

  if (people === null) return <p className="muted pad">Loading…</p>;
  const person = people.find((p) => p.id === me);
  const choose = (id) => { setCurrentPerson(id); setMe(id); setScreen("app"); reloadPeople(); };
  const startSetup = (p) => { setSetupFor(p || null); setScreen("onboard"); };

  if (screen === "onboard" || people.length === 0 || (person && !person.ready && screen === "app")) {
    return (
      <div className="app"><main className="main">
        <Onboarding person={setupFor || (person && !person.ready ? person : null)}
          onCancel={() => { reloadPeople(); setScreen(people.length ? "pick" : "onboard"); }}
          onDone={(id) => { location.hash = "board"; choose(id); }} />
      </main></div>
    );
  }
  if (!person || screen === "pick") {
    return (
      <div className="app"><main className="main">
        <PersonPicker people={people} onPick={(id) => { const p = people.find((x) => x.id === id); p.ready ? choose(id) : (setCurrentPerson(id), setMe(id), startSetup(p)); }}
          onAdd={() => startSetup(null)} />
      </main></div>
    );
  }
  return <Shortlist key={person.id} person={person} onSwitch={() => { reloadPeople(); setScreen("pick"); }} />;
}

function Shortlist({ person, onSwitch }) {
  const [tab, go] = useHashTab();
  const [stats, setStats] = useState(null);
  const [run, setRun] = useState(null);
  const [open, setOpen] = useState(null);
  const [version, setVersion] = useState(0); // bump to make lists reload
  const [preset, setPreset] = useState(null); // filters to open All matches with
  const poll = useRef(null);

  const loadStats = useCallback(() => api.stats().then(setStats).catch(() => {}), []);
  const bump = useCallback(() => { setVersion((v) => v + 1); loadStats(); }, [loadStats]);

  const watch = useCallback(() => {
    clearInterval(poll.current);
    poll.current = setInterval(async () => {
      const r = await api.refreshStatus().catch(() => null);
      setRun(r);
      if (!r || r.finished_at) {
        clearInterval(poll.current);
        bump();
      }
    }, 1500);
  }, [bump]);

  useEffect(() => {
    loadStats();
    api.refreshStatus().then((r) => { setRun(r); if (r && !r.finished_at) watch(); }).catch(() => {});
    return () => clearInterval(poll.current);
  }, [loadStats, watch]);

  const refresh = async () => {
    const r = await api.refresh().catch(() => null);
    if (r) { setRun(r); watch(); }
  };

  const running = run && !run.finished_at;
  const last = stats?.last_refresh;

  return (
    <div className="app">
      <header className="top">
        <div className="top-inner">
          <a className="brand" href="#today">
            <span className="mark" aria-hidden="true">▤</span>
            Shortlist
          </a>
          <nav>
            {TABS.map(([k, label]) => (
              <a key={k} href={`#${k}`} className={tab === k ? "on" : ""}>
                {label}
                {k === "pipeline" && stats?.follow_ups_due > 0 && <span className="dot" title="Follow-ups due" />}
              </a>
            ))}
          </nav>
          <div className="top-right">
            {stats && (
              <span className={`ai-pill ${stats.ai_enabled ? "on" : ""}`} title={stats.ai_enabled ? "Claude scores your best matches and writes apply kits" : "Add ANTHROPIC_API_KEY to backend/.env"}>
                {stats.ai_enabled ? `Claude on · ${stats.ai_read} read` : "Claude off · add key"}
              </span>
            )}
            <button className="person-pill" onClick={onSwitch} title="Switch person">
              <Avatar person={person} size={26} /><span>{person.name}</span><span className="caret" aria-hidden="true">▾</span>
            </button>
            <button className="btn" onClick={refresh} disabled={running}>
              {running ? `${STAGE[run.stage] || run.stage}…` : "Get new jobs"}
            </button>
          </div>
        </div>
        {running && (
          <div className="progress">
            <span className="bar" />
            <p>{run.detail || STAGE[run.stage]} · {run.fetched.toLocaleString()} postings read, {run.new_jobs.toLocaleString()} new</p>
          </div>
        )}
        {!running && last && (
          <p className="last-run">
            {last.stage === "failed" ? <span className="error">Last refresh failed: {last.error}</span>
              : <>Updated {ago(last.finished_at)} · {stats.open_jobs.toLocaleString()} open jobs on {stats.sources} boards · {stats.new_this_week} new matches this week</>}
          </p>
        )}
      </header>

      <main className="main">
        {tab === "today" && <Today stats={stats} onOpen={setOpen} version={version} go={go} openBoard={(f) => { setPreset(f); go("board"); }} />}
        {tab === "board" && <Board stats={stats} onOpen={setOpen} version={version} preset={preset} />}
        {tab === "pipeline" && <Applications onOpen={setOpen} version={version} />}
        {tab === "sources" && <Sources onChanged={bump} />}
        {tab === "profile" && <Profile onSaved={bump} />}
      </main>

      {open && <JobPanel id={open} aiEnabled={stats?.ai_enabled} onClose={() => setOpen(null)} onChanged={bump} />}
    </div>
  );
}
