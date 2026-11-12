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

    def test_country_locked(self):
        for loc, want in [("Remote: Ukraine", True), ("Remote (EMEA)", True), ("Remote - USA", False), ("Remote", False),
                          ("Remote: Brazil", True),
                          ("Remote: Anywhere in the World", False), ("Remote - SF Bay Area", False)]:
            self.assertEqual(country_locked(SimpleNamespace(location=loc)), want, loc)


class SourceTests(TestCase):
    def test_salary(self):
        self.assertEqual(parse_salary("Pay: $140,000 - $180,000 a year")[1:], (140000, 180000))
        self.assertEqual(parse_salary("$236K – $289K • Offers Equity")[1:], (236000, 289000))
        self.assertEqual(parse_salary("$25 - $30 per hour")[1:], (None, None))

    def test_board_links(self):
        text = "Apply at https://jobs.ashbyhq.com/linear/123 or https://boards.greenhouse.io/stripe/jobs/1"
        self.assertEqual(board_links(text), {("ashby", "linear"), ("greenhouse", "stripe")})
