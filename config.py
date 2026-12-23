"""All the settings you will want to edit live here."""

# ---- What to search for --------------------------------------------------
SEARCH_TERMS = [
    "data analyst",
    "business analyst",
    "business intelligence analyst",
    "analytics consultant",
    "data analytics consultant",
    "strategy analyst",
    "strategy consultant",
    "management consultant",
    "associate consultant",
    "strategy and operations associate",
    "decision science analyst",
    "product analyst",
]

# Where to search (Delhi NCR is covered by Delhi, Gurugram and Noida).
LOCATIONS = [
    "Mumbai, India",
    "Delhi, India",
    "Gurugram, India",
    "Noida, India",
    "Bengaluru, India",
]

# A job's location text must contain one of these (applies to every source,
# including company portals). Remote-only jobs are excluded.
LOCATION_KEYWORDS = [
    "mumbai", "navi mumbai", "thane", "bombay",
    "delhi", "gurgaon", "gurugram", "noida", "ghaziabad", "faridabad", "ncr",
    "bengaluru", "bangalore",
]
COUNTRY = "india"  # used by Indeed / Glassdoor

# Job platforms scraped via python-jobspy
# options: linkedin, indeed, glassdoor, naukri, google, zip_recruiter
SITES = ["linkedin", "indeed", "glassdoor", "naukri", "google"]

# ---- Freshness & eligibility ---------------------------------------------
HOURS_OLD = 48            # only jobs posted in the last N hours
RESULTS_PER_SEARCH = 25   # per site, per search term, per location
MAX_YEARS_REQUIRED = 3    # skip jobs whose stated minimum experience is above this

# A job title must contain at least one of these...
TITLE_INCLUDE = [
    "analyst", "analytics", "consultant", "consulting", "strategy",
    "strategic", "business intelligence", "insights", "decision science",
]
# ...and none of these (too senior / not relevant)
TITLE_EXCLUDE = [
    "director", "vp", "vice president", "head of", "principal", "chief",
    "manager", "intern", "internship", "engineer", "developer", "sales",
    "recruiter", "trainee",
]

# ---- Company career portals (public job-board APIs) -----------------------
# The token is the company's slug in its job-board URL, e.g.
#   boards.greenhouse.io/<token>   jobs.lever.co/<token>   jobs.ashbyhq.com/<token>
# Verify each token by opening the URL; add/remove companies freely.
GREENHOUSE_BOARDS = ["stripe", "databricks", "airbnb"]
LEVER_BOARDS = ["cred"]
ASHBY_BOARDS = ["ramp"]

# ---- Email ---------------------------------------------------------------
MAX_JOBS_PER_EMAIL = 60   # keeps the email readable; extra jobs go out in the next run
SEND_EMAIL_WHEN_EMPTY = False
