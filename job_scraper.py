import hashlib
import html
import json
import logging
import os
import re
import smtplib
import time
from datetime import datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import pandas as pd
import requests
from jobspy import scrape_jobs

import config

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("job-scraper")

SEEN_FILE = "seen_jobs.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (job-alert-bot)"}
NOW = datetime.now(timezone.utc)
CUTOFF = NOW - timedelta(hours=config.HOURS_OLD)


# ----------------------------------------------------------------- helpers
def strip_html(text: str) -> str:
    text = html.unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def val(row, key) -> str:
    v = row.get(key)
    return "" if v is None or (isinstance(v, float) and pd.isna(v)) else str(v)


def years_required(text: str):
    """Return the first 'N years ... experience' figure found, else None."""
    t = text.lower()
    pat = r"(\d{1,2})(?:\s*(?:-|–|to)\s*(\d{1,2}))?\s*\+?\s*(?:years|yrs)"
    for m in re.finditer(pat, t):
        window = t[max(0, m.start() - 80): m.end() + 80]
        if "experience" in window:
            return int(m.group(1)), (int(m.group(2)) if m.group(2) else None)
    return None


def title_ok(title: str) -> bool:
    t = title.lower()
    return any(k in t for k in config.TITLE_INCLUDE) and not any(
        re.search(rf"\b{re.escape(k)}\b", t) for k in config.TITLE_EXCLUDE
    )


def make_job(title, company, location, url, source, description, posted=""):
    desc = strip_html(description)
    yrs = years_required(desc)
    return {
        "title": title.strip(),
        "company": company.strip(),
        "location": location.strip(),
        "url": url,
        "source": source,
        "posted": posted,
        "overview": (desc[:350] + "…") if len(desc) > 350 else desc,
        "years": yrs,
    }


def location_ok(location: str) -> bool:
    loc = location.lower()
    return any(k in loc for k in config.LOCATION_KEYWORDS)


def eligible(job) -> bool:
    if not title_ok(job["title"]) or not location_ok(job["location"]):
        return False
    if job["years"] and job["years"][0] > config.MAX_YEARS_REQUIRED:
        return False
    return True


def job_key(job) -> str:
    raw = f'{job["company"]}|{job["title"]}|{job["location"]}'.lower()
    return hashlib.md5(raw.encode()).hexdigest()


# ------------------------------------------------------------ job platforms
def fetch_platforms():
    jobs = []
    for term in config.SEARCH_TERMS:
        for loc in config.LOCATIONS:
            try:
                df = scrape_jobs(
                    site_name=config.SITES,
                    search_term=term,
                    location=loc,
                    results_wanted=config.RESULTS_PER_SEARCH,
                    hours_old=config.HOURS_OLD,
                    country_indeed=config.COUNTRY,
                    linkedin_fetch_description=True,
                )
            except Exception as e:  # one failing site/term must not kill the run
                log.warning("Search failed for '%s' in %s: %s", term, loc, e)
                continue
            for _, r in df.iterrows():
                jobs.append(make_job(
                    val(r, "title"), val(r, "company"), val(r, "location"),
                    val(r, "job_url"), val(r, "site").title(),
                    val(r, "description"), val(r, "date_posted"),
                ))
            time.sleep(2)
    log.info("Platforms returned %d raw jobs", len(jobs))
    return jobs


# ---------------------------------------------------------- company portals
def get_json(url):
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r.json()


def fetch_greenhouse():
    out = []
    for token in config.GREENHOUSE_BOARDS:
        try:
            data = get_json(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true")
        except Exception as e:
            log.warning("Greenhouse %s failed: %s", token, e)
            continue
        for j in data.get("jobs", []):
            ts = datetime.fromisoformat(j["updated_at"])  # Greenhouse only exposes 'updated'
            if ts < CUTOFF:
                continue
            out.append(make_job(j["title"], token.title(), (j.get("location") or {}).get("name", ""),
                                j["absolute_url"], "Company portal (Greenhouse)",
                                j.get("content", ""), ts.date().isoformat()))
    return out


def fetch_lever():
    out = []
    for token in config.LEVER_BOARDS:
        try:
            data = get_json(f"https://api.lever.co/v0/postings/{token}?mode=json")
        except Exception as e:
            log.warning("Lever %s failed: %s", token, e)
            continue
        for j in data:
            ts = datetime.fromtimestamp(j["createdAt"] / 1000, tz=timezone.utc)
            if ts < CUTOFF:
                continue
            out.append(make_job(j["text"], token.title(), (j.get("categories") or {}).get("location", ""),
                                j["hostedUrl"], "Company portal (Lever)",
                                j.get("descriptionPlain", ""), ts.date().isoformat()))
    return out


def fetch_ashby():
    out = []
    for token in config.ASHBY_BOARDS:
        try:
            data = get_json(f"https://api.ashbyhq.com/posting-api/job-board/{token}")
        except Exception as e:
            log.warning("Ashby %s failed: %s", token, e)
            continue
        for j in data.get("jobs", []):
            ts = datetime.fromisoformat(j["publishedAt"].replace("Z", "+00:00"))
            if ts < CUTOFF:
                continue
            out.append(make_job(j["title"], token.title(), j.get("location", ""),
                                j["jobUrl"], "Company portal (Ashby)",
                                j.get("descriptionPlain", ""), ts.date().isoformat()))
    return out


# -------------------------------------------------------------------- email
def build_email(jobs):
    cards = []
    for j in jobs:
        y = j["years"]
        exp = "Not specified" if not y else (f"{y[0]}–{y[1]} years" if y[1] else f"{y[0]}+ years")
        cards.append(f"""
        <div style="border:1px solid #ddd;border-radius:8px;padding:14px;margin:12px 0;font-family:Arial,sans-serif">
          <div style="font-size:16px;font-weight:bold">{html.escape(j['title'])}</div>
          <div style="color:#555">{html.escape(j['company'])} · {html.escape(j['location'])}</div>
          <div style="color:#888;font-size:12px">Source: {html.escape(j['source'])} · Posted: {html.escape(j['posted'] or 'last 48h')}</div>
          <p style="margin:8px 0"><b>Experience asked:</b> {exp}</p>
          <p style="margin:8px 0">{html.escape(j['overview'] or 'No description available.')}</p>
          <a href="{html.escape(j['url'])}" style="display:inline-block;background:#1a73e8;color:#fff;
             padding:8px 14px;border-radius:5px;text-decoration:none">Apply →</a>
        </div>""")
    body = f"<h2>{len(jobs)} new jobs (last {config.HOURS_OLD}h)</h2>" + "".join(cards)
    text = "\n\n".join(f"{j['title']} | {j['company']} | {j['location']}\n{j['url']}" for j in jobs)
    return body, text


def send_via_gmail(jobs):
    user = os.environ.get("EMAIL_USER", "").strip()
    pwd = os.environ.get("EMAIL_PASS", "").replace(" ", "").strip()
    to = os.environ.get("EMAIL_TO", "").strip()
    missing = [n for n, v in (("EMAIL_USER", user), ("EMAIL_PASS", pwd), ("EMAIL_TO", to)) if not v]
    if missing:
        raise SystemExit(f"Secret(s) empty or missing: {', '.join(missing)}. Re-add them in repo Settings > Secrets.")

    html_body, text_body = build_email(jobs)
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"{len(jobs)} new analytics/strategy jobs – {NOW:%d %b %Y}"
    msg["From"], msg["To"] = user, to
    msg.attach(MIMEText(text_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))
    recipients = [a.strip() for a in to.split(",") if a.strip()]

    last_err = None
    for mode in ("ssl465", "starttls587"):
        try:
            if mode == "ssl465":
                server = smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60)
            else:
                server = smtplib.SMTP("smtp.gmail.com", 587, timeout=60)
                server.starttls()
            with server:
                server.login(user, pwd)
                server.sendmail(user, recipients, msg.as_string())
            log.info("Email sent with %d jobs (%s)", len(jobs), mode)
            return
        except smtplib.SMTPAuthenticationError as e:
            raise SystemExit(
                f"Gmail rejected the login for '{user}'. Check EMAIL_USER is a valid Gmail address "
                f"and EMAIL_PASS is a 16-character App Password. Details: {e}"
            )
        except Exception as e:
            log.warning("Email attempt via %s failed: %s", mode, e)
            last_err = e
    raise SystemExit(
        f"Could not send email for '{user}' (Gmail closed the connection). Most likely EMAIL_USER "
        f"is misspelled or EMAIL_PASS is not a valid App Password. Last error: {last_err}"
    )


def send_via_resend(jobs):
    key = os.environ["RESEND_API_KEY"].strip()
    to = os.environ.get("EMAIL_TO", "").strip()
    if not to:
        raise SystemExit("EMAIL_TO secret is empty.")
    sender = os.environ.get("EMAIL_FROM", "").strip() or "Job Alerts <onboarding@resend.dev>"
    html_body, text_body = build_email(jobs)
    r = requests.post(
        "https://api.resend.com/emails",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                 "User-Agent": "job-scraper/1.0"},
        json={"from": sender,
              "to": [a.strip() for a in to.split(",") if a.strip()],
              "subject": f"{len(jobs)} new analytics/strategy jobs – {NOW:%d %b %Y}",
              "html": html_body, "text": text_body},
        timeout=60,
    )
    if r.status_code >= 300:
        raise SystemExit(f"Resend rejected the email ({r.status_code}): {r.text[:300]}")
    log.info("Email sent via Resend with %d jobs", len(jobs))


def send_email(jobs):
    if os.environ.get("RESEND_API_KEY", "").strip():
        send_via_resend(jobs)
    else:
        send_via_gmail(jobs)


# --------------------------------------------------------------------- main
def load_seen():
    if os.path.exists(SEEN_FILE):
        with open(SEEN_FILE) as f:
            return json.load(f)
    return {}


def main():
    seen = load_seen()
    # forget entries older than 30 days
    seen = {k: v for k, v in seen.items()
            if datetime.fromisoformat(v) > NOW - timedelta(days=30)}

    raw = fetch_platforms() + fetch_greenhouse() + fetch_lever() + fetch_ashby()
    fresh, batch_keys = [], set()
    for j in raw:
        if not j["url"] or not eligible(j):
            continue
        k = job_key(j)
        if k in seen or k in batch_keys:
            continue
        batch_keys.add(k)
        fresh.append((k, j))

    # Jobs with a stated experience requirement first, then the rest.
    fresh.sort(key=lambda kj: kj[1]["years"] is None)
    fresh = fresh[: config.MAX_JOBS_PER_EMAIL]  # the remainder is sent in the next run
    batch_keys = {k for k, _ in fresh}
    fresh = [j for _, j in fresh]

    log.info("%d new eligible jobs after filtering/dedupe", len(fresh))
    if fresh or config.SEND_EMAIL_WHEN_EMPTY:
        send_email(fresh)
    for k in batch_keys:
        seen[k] = NOW.isoformat()
    with open(SEEN_FILE, "w") as f:
        json.dump(seen, f)


if __name__ == "__main__":
    main()
