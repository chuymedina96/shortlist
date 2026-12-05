"""Turn a resume into a starting profile: what jobs to look for, skills, years, where.

Works with no AI key (plain pattern matching good enough to start a search). With ANTHROPIC_API_KEY set, Claude
reads the resume instead and the guesses get much better. Either way the person checks and edits the result
before anything is searched.
"""
import io
import re
import zipfile
from datetime import date
from xml.etree import ElementTree

from .matching import tech_in

MAX_BYTES = 8 * 1024 * 1024


class ResumeError(Exception):
    pass


# ---------- reading the file ----------

def text_from_upload(f):
    """Plain text from an uploaded PDF, Word (.docx) or text file."""
    if f.size > MAX_BYTES:
        raise ResumeError("That file is over 8 MB. Try a smaller PDF, or paste the text instead.")
    name = (f.name or "").lower()
    data = f.read()
    if name.endswith(".pdf") or data[:5] == b"%PDF-":
        text = _pdf(data)
    elif name.endswith(".docx") or data[:2] == b"PK":
        text = _docx(data)
    elif name.endswith(".doc"):
        raise ResumeError("Old .doc files can't be read. Save it as PDF or .docx, or paste the text.")
    else:
        text = data.decode("utf-8", errors="ignore")
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    if len(text) < 80:
        raise ResumeError("We couldn't read much text from that file (it may be a scanned image). "
                          "Paste the text instead.")
    return text


def _pdf(data):
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        return "\n".join((p.extract_text() or "") for p in reader.pages[:10])
    except Exception as e:  # malformed or encrypted PDFs
        raise ResumeError(f"That PDF couldn't be opened ({type(e).__name__}). Try another copy, or paste the text.")


def _docx(data):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            xml = z.read("word/document.xml")
    except Exception:
        raise ResumeError("That Word file couldn't be opened. Save it as PDF, or paste the text.")
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    root = ElementTree.fromstring(xml)
    return "\n".join("".join(t.text or "" for t in p.iter(ns + "t")) for p in root.iter(ns + "p"))


# ---------- guessing a profile without AI ----------

# Words that make a short line look like a job title.
_TITLE_WORDS = re.compile(
    r"\b(engineer|developer|programmer|architect|analyst|specialist|technician|administrator|admin|coordinator|"
    r"manager|supervisor|assistant|associate|representative|rep|consultant|designer|accountant|bookkeeper|clerk|"
    r"cashier|teller|nurse|cna|lpn|rn|medical assistant|therapist|teacher|tutor|aide|paraprofessional|driver|"
    r"operator|mechanic|electrician|installer|agent|advisor|counselor|case manager|social worker|receptionist|"
    r"secretary|officer|scheduler|dispatcher|planner|buyer|recruiter|writer|editor|producer|marketer|"
    r"bartender|server|cook|chef|barista|stylist|cosmetologist|caregiver|housekeeper|custodian|"
    r"warehouse|picker|packer|forklift|loader|lead|foreman|inspector|auditor|paralegal|banker|underwriter|"
    r"processor|biller|coder|pharmacy tech\w*|phlebotomist|dental|hygienist|trainer|instructor|"
    r"store manager|sales associate|customer service)\b", re.I)
_SENTENCE = re.compile(r"\b(i|we|my|our|responsible|managed|led|built|developed|helped|worked|using|with)\b", re.I)
_DATES = re.compile(r"((?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+)?((?:19|20)\d{2})\s*"
                    r"(?:-|–|—|to)\s*((?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+)?"
                    r"((?:19|20)\d{2}|present|current|now|today)", re.I)
_CITY = re.compile(r"\b([A-Z][a-zA-Z.]+(?: [A-Z][a-zA-Z.]+){0,2}), ?(AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|"
                   r"KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|"
                   r"WV|WI|WY)\b")
_SECTION = re.compile(r"^\s*(skills|technical skills|core skills|key skills|certifications?|licenses?)\s*:?\s*$", re.I)
_NEXT_SECTION = re.compile(r"^\s*(experience|work experience|employment|education|projects|summary|references)\b", re.I)
_LEVEL = re.compile(r"^(senior|sr\.?|junior|jr\.?|lead|head|chief|principal|staff|assistant to the)\s+", re.I)
_TECH_HINT = re.compile(r"\b(engineer|developer|programmer|devops|software|sre)\b", re.I)


def _clean_title(line):
    line = _DATES.sub("", line)
    # "Cashier at Target, Chicago IL" / "Cashier | Target" / "Cashier - Target" -> "Cashier"
    line = re.split(r"\s(?:at|@)\s|\s[|–—-]\s|,\s|\s{2,}|\t|\(", line)[0]
    line = re.sub(r"[^\w&/+.' -]", "", line).strip(" .-")
    return line if 2 < len(line) <= 60 and len(line.split()) <= 7 else ""


def guess_titles(text):
    """Job titles in the order they appear (resumes list the latest first)."""
    out, seen = [], set()
    for raw in text.splitlines()[:250]:
        line = raw.strip(" •·*-\t")
        if not line or len(line) > 90 or len(line.split()) > 12 or _SENTENCE.search(line):
            continue
        if not _TITLE_WORDS.search(line):
            continue
        t = _clean_title(line)
        if not t or not _TITLE_WORDS.search(t):
            continue
        key = _LEVEL.sub("", t).lower()
        if key not in seen:
            seen.add(key)
            out.append(t)
    return out[:8]


def guess_years(text):
    """Total years of work, merging overlapping jobs. 'Present' counts to today."""
    spans, this_year = [], date.today().year
    for m in _DATES.finditer(text):
        start = int(m.group(2))
        end = this_year if not m.group(4)[0].isdigit() else int(m.group(4))
        if 1960 <= start <= end <= this_year:
            spans.append((start, end))
    total, last_end = 0, None
    for s, e in sorted(spans):
        if last_end is not None and s < last_end:
            s = last_end
        if e > s:
            total += e - s
        last_end = max(last_end or e, e)
    return min(total, 45)


def guess_skills(text):
    found = sorted(tech_in(text))
    lines, grab = text.splitlines(), False
    for line in lines:
        if _SECTION.match(line):
            grab = True
            continue
        if grab:
            if _NEXT_SECTION.match(line) or (line.isupper() and len(line) < 40):
                grab = False
                continue
            for part in re.split(r"[,•|;·]|\s{2,}", line.split(":", 1)[-1]):
                part = part.strip(" .-*")
                if 1 < len(part) <= 40 and len(part.split()) <= 5 and part.lower() not in {f.lower() for f in found}:
                    found.append(part)
    return found[:30]


def guess_city(text, default=""):
    head = "\n".join(text.splitlines()[:20])
    m = _CITY.search(head)
    if m:
        return f"{m.group(1).strip()}, {m.group(2)}"  # keep the state: "Cicero, IL" searches the Chicago area
    m = re.search(r"\b(chicago|new york|los angeles|houston|phoenix|dallas|atlanta|miami)\b", head, re.I)
    return m.group(1).title() if m else default


def general_titles(titles):
    """'Senior Customer Service Representative' also suggests 'Customer Service Representative'."""
    out = []
    for t in titles:
        base = _LEVEL.sub("", t).strip()
        for x in (base, t):
            if x and x.lower() not in {o.lower() for o in out}:
                out.append(x)
    return out


def draft_profile(text, name="", default_city="Chicago"):
    """A first guess at a profile. The person reviews it before any search runs."""
    titles = guess_titles(text)
    skills = guess_skills(text)
    tech = len(tech_in(text)) >= 4 or any(_TECH_HINT.search(t) for t in titles)
    roles = general_titles(titles)
    return {
        "name": name,
        "headline": titles[0] if titles else "",
        "kind": "tech" if tech else "general",
        "target_roles": roles[:4],
        "suggested_roles": roles[4:10],
        "skills": skills,
        "years_experience": guess_years(text),
        "home_city": guess_city(text, default_city) or default_city,
        "remote_ok": True,
        "hybrid_ok": True,
        "resume_text": text,
        "read_by": "patterns",
    }
