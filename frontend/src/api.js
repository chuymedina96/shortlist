// Which family member is using the app. Every request says who, so each person sees their own matches.
const PERSON_KEY = "shortlist.person";
export function currentPerson() {
  try { return Number(localStorage.getItem(PERSON_KEY)) || null; } catch { return null; }
}
export function setCurrentPerson(id) {
  try { id ? localStorage.setItem(PERSON_KEY, String(id)) : localStorage.removeItem(PERSON_KEY); } catch { /* private mode */ }
}

async function call(path, { method = "GET", body, form, person } = {}) {
  const headers = {};
  const who = person || currentPerson();
  if (who) headers["X-Person"] = String(who);
  if (body) headers["Content-Type"] = "application/json";
  const res = await fetch(`/api${path}`, {
    method,
    headers,
    body: form || (body ? JSON.stringify(body) : undefined),
  });
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) throw new Error(data?.detail || `Request failed (${res.status})`);
  return data;
}

export const api = {
  stats: () => call("/stats/"),
  today: () => call("/today/"),
  jobs: (params) => call(`/jobs/?${new URLSearchParams(params)}`),
  job: (id) => call(`/jobs/${id}/`),
  updateJob: (id, body) => call(`/jobs/${id}/`, { method: "PATCH", body }),
  scoreJob: (id) => call(`/jobs/${id}/score/`, { method: "POST" }),
  buildKit: (id) => call(`/jobs/${id}/kit/`, { method: "POST" }),
  addJob: (body) => call("/jobs/manual/", { method: "POST", body }),
  scoreMore: (count) => call("/jobs/score-more/", { method: "POST", body: { count } }),
  pipeline: () => call("/pipeline/"),
  applications: (params) => call(`/applications/?${new URLSearchParams(params)}`),
  sources: () => call("/sources/"),
  addSource: (url) => call("/sources/", { method: "POST", body: { url } }),
  toggleSource: (id, enabled) => call(`/sources/${id}/`, { method: "PATCH", body: { enabled } }),
  profile: () => call("/profile/"),
  saveProfile: (body, person) => call("/profile/", { method: "PUT", body, person }),
  people: () => call("/people/"),
  person: (id) => call(`/people/${id}/`),
  addPerson: (body) => call("/people/", { method: "POST", body }),
  updatePerson: (id, body) => call(`/people/${id}/`, { method: "PATCH", body }),
  removePerson: (id) => call(`/people/${id}/`, { method: "DELETE" }),
  readResume: (id, file, text) => {
    const form = new FormData();
    if (file) form.append("file", file);
    if (text) form.append("text", text);
    return call(`/people/${id}/resume/`, { method: "POST", form, person: id });
  },
  refresh: () => call("/refresh/", { method: "POST" }),
  refreshStatus: () => call("/refresh/"),
};
