"""Turn a raw job posting into an at-a-glance brief: company, role, requirements, pay, flags.

Pure text heuristics (no AI key needed): split the posting at its own headings, bucket each
heading into a known section, pull pay figures and the sentences that matter for scheduling
(shifts, time zones, travel, background checks, office days).
"""
import re

SECTIONS = [
    ("about", r"about (us|the company|[\w .&'-]{2,40})$|who we are|our (mission|story|company)|company overview|why (join|work)"),
    ("role", r"about the (role|job|position|team)|the role|the opportunity|role overview|what you('|’)?ll (do|own|be doing|work on)|"
             r"responsibilit|in this role|your (impact|day|mission)|job (summary|description)|position summary|what the job involves"),
    ("requirements", r"requirements|qualifications|what you('|’)?ll (bring|need)|what you bring|who you are|you (have|bring|might be)|"
                     r"must.have|what we('|’)?re looking for|what we look for|you will need|minimum|basic qual|skills|about you|ideal candidate|experience"),
    ("nice", r"nice to have|bonus|preferred|pluses|stand out|extra credit|set you apart"),
    ("pay", r"compensation|salary|pay (range|transparency)|base pay|total rewards"),
    ("benefits", r"benefits|perks|what we offer|why you('|’)?ll love|what('|’)?s in it for you"),
]
FLAG_RE = re.compile(
    r"(shift|schedule|hours|weekend|holiday|on-call|on call|time ?zone|\b(ET|EST|CT|CST|PT|PST|GMT)\b|in[- ]office|hybrid|"
    r"onsite|on-site|relocat|travel|background check|drug|license|clearance|arbitration|contract|1099|part[- ]time|commute)", re.I)
PAY_RE = re.compile(r"\$\s?\d[\d,]*(?:\.\d+)?\s*[kK]?(?:\s*(?:-|–|—|to)\s*\$?\s?\d[\d,]*(?:\.\d+)?\s*[kK]?)?(?:\s*(?:per|/|an?)\s*(?:hour|hr|year|yr|annually))?")


def _lines(text):
    text = re.sub(r"\r", "", text or "")
    return [l.strip() for l in text.split("\n")]


def _heading_kind(line):
    s = line.strip().strip(":").strip("*#- ").strip()
    if not s or len(s) > 70 or s.endswith(".") or s.startswith("•"):
        return None
    low = s.lower()
    for kind, pat in SECTIONS:
        if re.search(pat, low):
            return kind
    return None


def _clip(text, n=1600):
    text = re.sub(r"\n{3,}", "\n\n", text.strip())
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + " …"


def make_brief(job):
    desc = job.description or ""
    out = {k: "" for k, _ in SECTIONS}
    current, intro = None, []
    for line in _lines(desc):
        kind = _heading_kind(line)
        if kind:
            current = kind
            continue
        if not line:
            if current:
                out[current] += "\n"
            continue
        if current:
            out[current] += line + "\n"
        else:
            intro.append(line)
    # Postings with no headings: the opening paragraph is usually about the company.
    if not out["about"] and intro:
        out["about"] = "\n".join(intro[:6])
    elif intro and not out["role"]:
        out["role"] = "\n".join(intro[:8])
    brief = {k: _clip(v) for k, v in out.items() if v.strip()}

    # Pay: structured fields first, then whatever the posting says.
    pay = job.salary_text or ""
    if not pay and job.salary_min:
        pay = f"${job.salary_min:,}" + (f" – ${job.salary_max:,}" if job.salary_max and job.salary_max != job.salary_min else "")
    found = []
    for m in PAY_RE.finditer(desc):
        txt, after = m.group(0).strip(), desc[m.end():m.end() + 12].lower()
        if re.match(r"\s?(m\b|mm\b|bn\b|b\b|million|billion)", after) or not re.search(r"\d{2}", txt):
            continue  # funding / valuation amounts, not pay
        if txt not in found and txt not in pay:
            found.append(txt)
    if found:
        pay = (pay + " · " if pay else "") + " / ".join(found[:3])
    brief["pay_summary"] = pay or "Not listed in the posting"

    # Sentences that affect whether the job fits your life.
    sents = re.split(r"(?<=[.!?])\s+|\n", desc)
    flags = []
    for s in sents:
        s = s.strip(" •-")
        if 15 < len(s) < 260 and FLAG_RE.search(s) and s not in flags:
            flags.append(s)
    if flags:
        brief["flags"] = flags[:8]
    return brief
