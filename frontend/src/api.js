async function call(path, { method = "GET", body } = {}) {
  const res = await fetch(`/api${path}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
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
  sources: () => call("/sources/"),
  addSource: (url) => call("/sources/", { method: "POST", body: { url } }),
  toggleSource: (id, enabled) => call(`/sources/${id}/`, { method: "PATCH", body: { enabled } }),
  profile: () => call("/profile/"),
  saveProfile: (body) => call("/profile/", { method: "PUT", body }),
  refresh: () => call("/refresh/", { method: "POST" }),
  refreshStatus: () => call("/refresh/"),
};
