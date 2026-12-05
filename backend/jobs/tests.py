from types import SimpleNamespace

from django.test import TestCase

from .matching import country_locked, quick_score, role_phrases
from .models import Profile
from .sources import board_links, parse_salary


def job(title, location="Remote - USA", remote=True, description="", salary_text="", lo=None, hi=None):
    return SimpleNamespace(title=title, location=location, remote=remote, description=description, posted_at=None,
                           salary_min=lo, salary_max=hi, salary_text=salary_text)


class MatchingTests(TestCase):
    def setUp(self):
        self.p = Profile.objects.create(
            target_roles=["DevOps Engineer", "Site Reliability Engineer", "Full Stack Engineer", "Software Engineer"],
            skills=["AWS", "Kubernetes", "Terraform", "Python", "Django", "React"], years_experience=5,
            home_city="Chicago", target_cities=["New York", "Los Angeles"], remote_scope="global",
            min_salary=60000, target_salary=80000, open_regions=["Latin America"])

    def test_role_match_uses_whole_words(self):
        rx = role_phrases(["AI Engineer"])
        self.assertTrue(rx.search("Senior AI Engineer"))
        self.assertFalse(rx.search("Maintenance Technician"))

    def test_titles_that_are_never_yours(self):
        for t in ["Director of Engineering", "Sales Engineer", "Mechanical Engineer", "Freelance AI Trainer"]:
            self.assertFalse(quick_score(job(t), self.p).role_match, t)

    def test_senior_is_target_staff_is_reach(self):
        d = "AWS, Kubernetes, Terraform, Python. 4+ years of experience."
        self.assertEqual(quick_score(job("DevOps Engineer", description=d), self.p).quick_tier, "safe")
        self.assertEqual(quick_score(job("Senior DevOps Engineer", description=d), self.p).quick_tier, "target")
        self.assertEqual(quick_score(job("Staff Site Reliability Engineer", description=d), self.p).quick_tier, "reach")

    def test_contract_and_clearance_never_safe(self):
        d = "AWS, Kubernetes, Terraform, Python."
        self.assertNotEqual(quick_score(job("DevOps Engineer (Contract)", description=d), self.p).quick_tier, "safe")
        self.assertEqual(quick_score(job("DevOps Engineer", description=d + " Active Secret clearance required."),
                                     self.p).quick_tier, "reach")

    def test_locations(self):
        self.assertTrue(quick_score(job("DevOps Engineer", "Chicago, IL", remote=False), self.p).location_ok)
        self.assertTrue(quick_score(job("DevOps Engineer", "New York, NY", remote=False), self.p).location_ok)
        self.assertFalse(quick_score(job("DevOps Engineer", "Austin, TX", remote=False), self.p).location_ok)
        locked = quick_score(job("DevOps Engineer", "Remote: Croatia", description="AWS Kubernetes"), self.p)
        self.assertTrue(locked.location_ok)  # open to global remote...
        self.assertEqual(locked.quick_tier, "reach")  # ...but it usually needs you to live there

    def test_chicago_area_includes_suburbs_and_nw_indiana(self):
        for loc in ["Chicago, IL", "Naperville, IL", "Schaumburg, Illinois", "Buffalo Grove, IL", "Hammond, IN",
                    "Merrillville, Indiana", "Valparaiso, IN", "Gary, IN", "Chicago or Peoria, IL", "Chicagoland"]:
            j = quick_score(job("DevOps Engineer", loc, remote=False), self.p)
            self.assertEqual(j.region, "home", loc)
        for loc in ["Springfield, IL", "Peoria, IL", "Champaign, IL", "Indianapolis, IN", "Gary Smith Co, Austin, TX"]:
            j = quick_score(job("DevOps Engineer", loc, remote=False), self.p)
            self.assertNotEqual(j.region, "home", loc)

    def test_low_hourly_pay_is_under_floor(self):
        j = quick_score(job("Technical Support Specialist", "Remote - USA", lo=37440, hi=45760), self.p)
        self.assertTrue(any("under your" in n for n in j.quick_notes), j.quick_notes)

    def test_suburban_home_searches_the_metro(self):
        from types import SimpleNamespace as NS
        for home in ["Cicero, IL", "Hammond, IN", "chicago"]:
            p = NS(**{**{f: getattr(self.p, f) for f in ("target_roles", "skills", "years_experience", "target_cities",
                                                          "remote_scope", "remote_ok", "hybrid_ok", "min_salary",
                                                          "target_salary", "open_regions", "notes")}, "home_city": home})
            self.assertEqual(quick_score(job("DevOps Engineer", "Chicago, IL", remote=False), p).region, "home", home)
        self.assertEqual(quick_score(job("DevOps Engineer", "Austin, TX", remote=False), NS(
            **{**{f: getattr(self.p, f) for f in ("target_roles", "skills", "years_experience", "target_cities",
                                                   "remote_scope", "remote_ok", "hybrid_ok", "min_salary",
                                                   "target_salary", "open_regions", "notes")}, "home_city": "Peoria, IL"})).region,
            "elsewhere")

    def test_latin_america_and_spanish_titles(self):
        d = "Experiencia con AWS, Kubernetes, Terraform y Python. 3+ años de experiencia."
        j = quick_score(job("Ingeniero DevOps Semi Senior", "Remoto: México, Colombia", description=d), self.p)
        self.assertTrue(j.role_match)
        self.assertEqual(j.region, "remote-latam")
        self.assertEqual(j.years_required, 3)
        self.assertIn(j.quick_tier, ("safe", "target"))

    def test_pay_notes(self):
        d = "AWS, Kubernetes, Terraform, Python."
        under = quick_score(job("DevOps Engineer", description=d, lo=40000, hi=50000), self.p)
        self.assertTrue(any("under your" in n for n in under.quick_notes))
        fits = quick_score(job("DevOps Engineer", description=d, lo=70000, hi=90000), self.p)
        self.assertTrue(any("in your range" in n for n in fits.quick_notes))

    def test_adjacent_track_remote_or_home_city(self):
        for t in ["Technical Support Specialist", "Customer Success Manager", "Implementation Specialist",
                  "IT Support Analyst", "QA Analyst", "Bilingual Support Specialist (Spanish)", "Technical Writer",
                  "Systems Administrator", "Linux Administrator", "NOC Technician", "Content Manager",
                  "Content Operations Specialist", "Release Manager", "Help Desk Analyst", "M365 Administrator"]:
            j = quick_score(job(t, "Remote - USA"), self.p)
            self.assertTrue(j.role_match, t)
            self.assertEqual(j.track, "adjacent", t)
        # Same title in an office elsewhere isn't on the adjacent track; in your home city it is.
        self.assertFalse(quick_score(job("Technical Support Specialist", "Austin, TX", remote=False), self.p).role_match)
        local = quick_score(job("Data Analyst", "Chicago, IL", remote=False), self.p)
        self.assertEqual((local.role_match, local.track), (True, "adjacent"))
        # Engineering roles stay on the tech track.
        self.assertEqual(quick_score(job("DevOps Engineer", description="AWS"), self.p).track, "tech")

    def test_adjacent_track_skips_other_fields(self):
        for t in ["Director of Customer Success", "Account Executive", "Registered Nurse", "Sales Development Rep",
                  "AI Rater", "Medical Billing Support",
                  "Social Media Content Creator", "Content Marketing Manager"]:
            self.assertFalse(quick_score(job(t, "Remote - USA"), self.p).role_match, t)

    def test_country_locked(self):
        for loc, want in [("Remote: Ukraine", True), ("Remote (EMEA)", True), ("Remote - USA", False), ("Remote", False),
                          ("Remote: Brazil", True),
                          ("Remote: Anywhere in the World", False), ("Remote - SF Bay Area", False)]:
            self.assertEqual(country_locked(SimpleNamespace(location=loc)), want, loc)


class SourceTests(TestCase):
    def test_hourly_pay_is_annualized(self):
        self.assertEqual(parse_salary("Pay: $18 - $22 per hour"), ("$18 - $22 per hour", 37440, 45760))
        self.assertEqual(parse_salary("$20.50/hr")[1:], (42640, 42640))
        self.assertEqual(parse_salary("$95k-$120k")[1:], (95000, 120000))  # yearly still wins

    def test_salary(self):
        self.assertEqual(parse_salary("Pay: $140,000 - $180,000 a year")[1:], (140000, 180000))
        self.assertEqual(parse_salary("$236K – $289K • Offers Equity")[1:], (236000, 289000))
        self.assertEqual(parse_salary("$25 - $30 per hour")[1:], (52000, 62400))  # hourly, annualized

    def test_board_links(self):
        text = "Apply at https://jobs.ashbyhq.com/linear/123 or https://boards.greenhouse.io/stripe/jobs/1"
        self.assertEqual(board_links(text), {("ashby", "linear"), ("greenhouse", "stripe")})


class TrackingTests(TestCase):
    """Application tracking: calendar weeks, period ranges and the weekly chart."""

    def setUp(self):
        from datetime import date, datetime, time
        from django.utils import timezone as tz
        from .models import Job, Match, Person, Source
        self.date, self.Job, self.Match = date, Job, Match
        self.today = date(2026, 11, 22)  # a Sunday
        self.me = Person.objects.create(name="Me", is_owner=True)
        src = Source.objects.create(kind="greenhouse", slug="acme", name="Acme")
        manual = Source.objects.create(kind="manual", slug="", name="By hand")

        def make(i, day, status="applied", source=src, region="remote-us", hour=10):
            job = Job.objects.create(source=source, external_id=str(i), company=f"Co{i}", title="DevOps Engineer",
                                     url="https://x.test")
            return Match.objects.create(person=self.me, job=job, status=status, region=region,
                                        applied_at=tz.make_aware(datetime.combine(day, time(hour))))
        make(1, date(2026, 11, 22))                       # this week (Sunday)
        make(2, date(2026, 11, 16), status="rejected")    # this week (Monday)
        make(3, date(2026, 11, 15), source=manual)        # last week (Sunday)
        make(4, date(2026, 11, 9), status="interviewing", region="home")  # last week (Monday)
        make(5, date(2026, 10, 1))                        # long ago
        make(6, date(2026, 11, 22), hour=23)              # 11pm Chicago = next day in UTC; still Nov 22 here
        saved = Job.objects.create(source=src, external_id="7", company="Saved", title="x", url="https://x.test")
        Match.objects.create(person=self.me, job=saved, status="saved")  # never sent: never counted
        # Someone else's application never shows up in my numbers.
        other = Person.objects.create(name="Cousin")
        Match.objects.create(person=other, job=saved, status="applied",
                             applied_at=tz.make_aware(datetime.combine(date(2026, 11, 20), time(10))))

    def test_weeks_start_monday(self):
        from .tracking import week_start
        self.assertEqual(week_start(self.today), self.date(2026, 11, 16))
        self.assertEqual(week_start(self.date(2026, 11, 16)), self.date(2026, 11, 16))

    def test_resolve_range(self):
        from .tracking import resolve_range
        d = self.date
        self.assertEqual(resolve_range({}, self.today)[:2], (d(2026, 11, 16), d(2026, 11, 22)))
        self.assertEqual(resolve_range({"period": "last_week"}, self.today)[:2], (d(2026, 11, 9), d(2026, 11, 15)))
        self.assertEqual(resolve_range({"period": "all"}, self.today)[:2], (None, None))
        self.assertEqual(resolve_range({"week": "2026-11-11"}, self.today)[:2], (d(2026, 11, 9), d(2026, 11, 15)))
        self.assertEqual(resolve_range({"from": "2026-11-20", "to": "2026-11-01"}, self.today)[:2],
                         (d(2026, 11, 1), d(2026, 11, 20)))  # swapped bounds are forgiven
        self.assertEqual(resolve_range({"week": "garbage"}, self.today)[:2], (d(2026, 11, 16), d(2026, 11, 22)))

    def _get(self, **params):
        from unittest import mock
        with mock.patch("django.utils.timezone.localdate", return_value=self.today):
            return self.client.get("/api/applications/", params, HTTP_X_PERSON=str(self.me.id)).json()

    def test_this_week_counts_local_days(self):
        r = self._get()
        self.assertEqual(r["summary"]["total"], 3)  # jobs 1, 2 and the 11pm job 6
        self.assertEqual(r["summary"]["previous"], 2)  # jobs 3 and 4 last week
        self.assertEqual(r["all_time"], 6)
        self.assertEqual(len(r["days"]), 7)
        self.assertEqual(r["weeks"][-1], {"start": "2026-11-16", "end": "2026-11-22", "count": 3, "heard": 1})
        self.assertEqual(r["weeks"][-2]["count"], 2)

    def test_filters_combine_with_period(self):
        self.assertEqual(self._get(period="all", via="manual")["summary"]["total"], 1)
        self.assertEqual(self._get(period="all", where="chicago")["summary"]["total"], 1)
        self.assertEqual(self._get(period="all", flag="heard")["summary"]["total"], 2)
        self.assertEqual(self._get(period="all", status="applied")["summary"]["waiting"], 4)
        self.assertEqual(self._get(period="last_week", q="co4")["summary"]["interviewing"], 1)

    def test_summary_rates(self):
        s = self._get(period="all")["summary"]
        self.assertEqual((s["heard"], s["heard_rate"], s["interview_rate"]), (2, 33, 17))

    def test_streak(self):
        from .tracking import streak
        d = self.date
        self.assertEqual(streak([d(2026, 11, 20), d(2026, 11, 21), d(2026, 11, 22)], self.today), 3)
        self.assertEqual(streak([d(2026, 11, 20), d(2026, 11, 21)], self.today), 2)  # today not over yet
        self.assertEqual(streak([d(2026, 11, 19)], self.today), 0)

    def test_moving_to_interviewing_records_applied_date(self):
        j = self.Job.objects.get(external_id="7")
        self.client.patch(f"/api/jobs/{j.id}/", {"status": "interviewing"}, content_type="application/json",
                          HTTP_X_PERSON=str(self.me.id))
        self.assertIsNotNone(self.Match.objects.get(person=self.me, job=j).applied_at)

    def test_applied_date_can_be_corrected(self):
        j = self.Job.objects.get(external_id="1")
        self.client.patch(f"/api/jobs/{j.id}/", {"applied_at": "2026-11-18T15:00:00-06:00"},
                          content_type="application/json", HTTP_X_PERSON=str(self.me.id))
        self.assertEqual(str(self.Match.objects.get(person=self.me, job=j).applied_at.date()), "2026-11-18")


class GeneralFieldTests(TestCase):
    """Someone outside tech: their roles match as whole phrases, with no engineering rules."""

    def setUp(self):
        self.p = Profile.objects.create(kind="general", target_roles=["Customer Service Representative", "Retail Sales Associate"],
                                        skills=["Cash handling", "Bilingual Spanish", "POS"], years_experience=4,
                                        home_city="Chicago", remote_ok=True, hybrid_ok=True, min_salary=37000)

    def test_roles_match_with_common_alternatives(self):
        for t in ["Customer Service Representative", "Customer Service Agent", "Bilingual Customer Service Rep",
                  "Retail Sales Associate", "Senior Customer Service Specialist"]:
            self.assertTrue(quick_score(job(t, "Chicago, IL", remote=False), self.p).role_match, t)

    def test_no_engineering_synonym_leaks(self):
        # "retail" contains "ai": it must not turn into an AI / machine learning search.
        for t in ["Machine Learning Engineer", "AI Researcher", "Software Engineer", "Director of Customer Service"]:
            self.assertFalse(quick_score(job(t, "Chicago, IL", remote=False), self.p).role_match, t)

    def test_hourly_is_fine_but_low_pay_sinks(self):
        ok = quick_score(job("Customer Service Representative", "Chicago, IL", remote=False,
                             salary_text="$22 per hour", lo=45760, hi=45760), self.p)
        low = quick_score(job("Customer Service Representative", "Chicago, IL", remote=False,
                              salary_text="$15 per hour", lo=31200, hi=31200), self.p)
        self.assertNotIn("- Contract, part-time or hourly", ok.quick_notes)
        self.assertGreater(ok.quick_score, low.quick_score)

    def test_skills_count(self):
        j = quick_score(job("Customer Service Representative", "Remote - USA",
                            description="Must be bilingual Spanish. Cash handling and POS experience."), self.p)
        self.assertIn("+ Mentions 3 of your skills", j.quick_notes)


class ResumeDraftTests(TestCase):
    RESUME = """Maria Lopez
Cicero, IL · maria@example.com

EXPERIENCE
Customer Service Representative | Comcast            Mar 2021 - Present
- Resolved 60+ billing and service calls a day in English and Spanish
Sales Associate at Target, Chicago IL                Jun 2018 - Feb 2021
- Ran the register and handled returns

SKILLS
Cash handling, Bilingual Spanish, Microsoft Excel, Salesforce

EDUCATION
Morton College, 2018
"""

    def test_draft(self):
        from .profiles import draft_profile
        d = draft_profile(self.RESUME, "Maria")
        self.assertEqual(d["kind"], "general")
        self.assertIn("Customer Service Representative", d["target_roles"])
        self.assertIn("Sales Associate", d["target_roles"])
        self.assertEqual(d["home_city"], "Cicero, IL")
        self.assertIn("Cash handling", d["skills"])
        self.assertEqual(d["years_experience"], 8)  # 2018 to now, overlapping jobs merged

    def test_docx_and_text_upload(self):
        import io
        import zipfile
        from django.core.files.uploadedfile import SimpleUploadedFile
        from .profiles import ResumeError, text_from_upload
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            paras = "".join(f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>" for line in self.RESUME.splitlines())
            z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/'
                       f'wordprocessingml/2006/main"><w:body>{paras}</w:body></w:document>')
        text = text_from_upload(SimpleUploadedFile("maria.docx", buf.getvalue()))
        self.assertIn("Customer Service Representative", text)
        with self.assertRaises(ResumeError):
            text_from_upload(SimpleUploadedFile("tiny.txt", b"hi"))


class PeopleTests(TestCase):
    """Each person gets their own matches and statuses; jobs are shared."""

    def setUp(self):
        from .models import Job, Source
        src = Source.objects.create(kind="greenhouse", slug="acme", name="Acme")
        self.jobs = [Job.objects.create(source=src, external_id=str(i), company="Acme", title=t, location="Chicago, IL",
                                        url="https://x.test", description="AWS Kubernetes Python")
                     for i, t in enumerate(["DevOps Engineer", "Customer Service Representative", "Nurse"])]

    def _add(self, name, **profile):
        from .models import Person
        r = self.client.post("/api/people/", {"name": name}, content_type="application/json").json()
        pid = r["id"]
        from unittest import mock
        from .refresh import rescore_person
        with mock.patch("jobs.views._rescore_in_background"):  # no background threads in tests
            self.client.put("/api/profile/", profile, content_type="application/json", HTTP_X_PERSON=str(pid))
        rescore_person(Person.objects.get(pk=pid))  # the API does this in the background; do it inline here
        return pid

    def test_first_person_is_owner_and_searches_are_separate(self):
        me = self._add("Chuy", target_roles=["DevOps Engineer"], skills=["AWS"], resume_text="x" * 100)
        cousin = self._add("Maria", kind="general", target_roles=["Customer Service Representative"],
                           skills=["Spanish"], resume_text="y" * 100)
        people = {p["name"]: p for p in self.client.get("/api/people/").json()}
        self.assertTrue(people["Chuy"]["is_owner"])
        self.assertFalse(people["Maria"]["is_owner"])
        self.assertEqual((people["Chuy"]["matches"], people["Maria"]["matches"]), (1, 1))

        mine = self.client.get("/api/jobs/", HTTP_X_PERSON=str(me)).json()["results"]
        hers = self.client.get("/api/jobs/", HTTP_X_PERSON=str(cousin)).json()["results"]
        self.assertEqual([j["title"] for j in mine], ["DevOps Engineer"])
        self.assertEqual([j["title"] for j in hers], ["Customer Service Representative"])

        # Her applying doesn't touch my pipeline.
        job_id = hers[0]["id"]
        self.client.patch(f"/api/jobs/{job_id}/", {"status": "applied"}, content_type="application/json",
                          HTTP_X_PERSON=str(cousin))
        self.assertEqual(self.client.get(f"/api/jobs/{job_id}/", HTTP_X_PERSON=str(me)).json()["status"], "new")
        self.assertEqual(self.client.get("/api/stats/", HTTP_X_PERSON=str(cousin)).json()["pipeline"]["applied"], 1)
        self.assertEqual(self.client.get("/api/stats/", HTTP_X_PERSON=str(me)).json()["pipeline"]["applied"], 0)

    def test_owner_cannot_be_removed(self):
        me = self._add("Chuy", target_roles=["DevOps Engineer"], resume_text="x" * 100)
        self.assertEqual(self.client.delete(f"/api/people/{me}/").status_code, 400)

    def test_resume_endpoint_reads_text(self):
        pid = self.client.post("/api/people/", {"name": "Maria"}, content_type="application/json").json()["id"]
        d = self.client.post(f"/api/people/{pid}/resume/", {"text": ResumeDraftTests.RESUME}).json()
        self.assertIn("Customer Service Representative", d["target_roles"])
        self.assertEqual(self.client.post(f"/api/people/{pid}/resume/", {"text": "too short"}).status_code, 400)
