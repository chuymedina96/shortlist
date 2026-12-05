"""Link a Job to the tailored materials in ../applications/<slug>/ and its entry in APPLICATIONS.txt."""
import os
import re
from functools import lru_cache
from pathlib import Path

APPS_DIR = Path(__file__).resolve().parents[2] / "applications"
# Optional plain-text log of applications sent (one block per job). Set APPLICATIONS_LOG in .env.
LOG_FILE = Path(os.environ.get("APPLICATIONS_LOG", APPS_DIR / "APPLICATIONS.txt")).expanduser()
# File names the resume builder writes into each applications/<slug>/ folder.
RESUME_PDF = os.environ.get("RESUME_PDF", "Resume.pdf")
COVER_PDF = os.environ.get("COVER_PDF", "Cover_Letter.pdf")


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


@lru_cache(maxsize=1)
def _folders():
    out = []
    if not APPS_DIR.exists():
        return out
    for d in sorted(APPS_DIR.iterdir()):
        jt = d / "job.txt"
        if d.is_dir() and jt.exists():
            lines = jt.read_text().splitlines()
            head = lines[0] if lines else ""
            company, _, title = head.partition(" · ")
            url = lines[1].strip() if len(lines) > 1 else ""
            out.append({"folder": d, "company": company, "title": title, "url": url})
    return out


def find_folder(job):
    folders = _folders()
    url = (job.url or "").split("?")[0].rstrip("/")
    for f in folders:
        if url and f["url"].split("?")[0].rstrip("/") == url:
            return f["folder"]
    c, t = _norm(job.company), _norm(job.title)
    for f in folders:
        if c and _norm(f["company"]).startswith(c[:8]) and (not t or _norm(f["title"])[:12] == t[:12]):
            return f["folder"]
    for f in folders:
        if c and len(c) >= 4 and (_norm(f["company"]).startswith(c[:6]) or c.startswith(_norm(f["company"])[:6])):
            return f["folder"]
    return None


def materials(job):
    d = find_folder(job)
    if not d:
        return None
    cover = d / "cover_letter.txt"
    return {
        "folder": d.name,
        "resume": (d / RESUME_PDF).exists(),
        "cover_pdf": (d / COVER_PDF).exists(),
        "cover_letter": cover.read_text() if cover.exists() else "",
    }


def log_entry(job):
    """The block for this job in APPLICATIONS.txt (matched by URL, then company name)."""
    if not LOG_FILE.exists():
        return ""
    blocks = re.split(r"\n(?=✅|⏭|\d+\.\s)", LOG_FILE.read_text())
    url = (job.url or "").split("?")[0]
    if url:
        for b in blocks:
            if url in b:
                return b.strip()
    c = (job.company or "").strip().lower()
    for b in blocks:
        first = b.strip().split("\n")[0].lower()
        if c and len(c) >= 3 and c in first:
            return b.strip()
    return ""
