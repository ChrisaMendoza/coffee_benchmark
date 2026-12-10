"""Download politely: one Session, an honest User-Agent, robots.txt respected, pauses, retries.
Ideas from CM1 (Session = one reused connection), CM2 §12 (responsible scraping) and lab 4 lesson 2."""
import logging
import random
import time
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import requests

# an honest robot name, with the project: the site knows who we are (lab 4, lesson 2, "Fix A")
USER_AGENT = "Mozilla/5.0 (compatible; ESILV-CoffeeBenchmark/1.0; student project; educational use)"
ROBOT_NAME = "ESILV-CoffeeBenchmark"

log = logging.getLogger("coffee")


class Fetcher:
    def __init__(self, delay=6.0, tries=3, timeout=20, save_raw=None):
        self.session = requests.Session()          # keeps the connection open + the cookies
        self.session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "fr-FR,fr;q=0.9"})
        self.delay = delay                         # pause between 2 requests (seconds)
        self.tries = tries
        self.timeout = timeout
        self.save_raw = save_raw                   # function(site, response) to keep the raw data (ELT), or None
        self.robots = {}                           # one RobotFileParser per site
        self.site = None                           # the current site (for the raw data)
        self.nb_requests = 0

    # ---------- robots.txt ----------
    def robots_for(self, url):
        """Reads the site's robots.txt only once (with OUR session, so our User-Agent)."""
        host = "{0.scheme}://{0.netloc}".format(urlsplit(url))
        if host not in self.robots:
            rp = RobotFileParser()
            try:
                r = self.session.get(host + "/robots.txt", timeout=self.timeout)
                if r.status_code == 200:
                    rp.parse(r.text.splitlines())
                elif r.status_code in (401, 403):
                    rp.disallow_all = True         # robots.txt forbidden -> we treat everything as forbidden
                else:
                    rp.allow_all = True            # no robots.txt -> nothing is forbidden
            except requests.RequestException:
                rp.allow_all = True
            self.robots[host] = rp
            time.sleep(self.delay)
        return self.robots[host]

    def robots_text(self, url):
        """The raw text of robots.txt (to find the Sitemap: lines)."""
        host = "{0.scheme}://{0.netloc}".format(urlsplit(url))
        try:
            r = self.session.get(host + "/robots.txt", timeout=self.timeout)
            return r.text if r.status_code == 200 else ""
        except requests.RequestException:
            return ""

    def allowed(self, url):
        return self.robots_for(url).can_fetch(ROBOT_NAME, url)

    # ---------- polite GET ----------
    def get(self, url, params=None):
        """GET with robots.txt, timeout, retries and pause. Returns the response (200) or None."""
        if not self.allowed(url):
            log.warning("robots.txt says no: %s", url)
            return None

        for attempt in range(1, self.tries + 1):
            try:
                r = self.session.get(url, params=params, timeout=self.timeout)
            except requests.RequestException as error:
                log.warning("%s: try %d failed (%s)", url, attempt, type(error).__name__)
                time.sleep(5 * attempt)
                continue
            finally:
                self.nb_requests += 1
                time.sleep(self.delay + random.uniform(0, 1))     # polite pause, not too regular

            if r.status_code == 429:                              # too fast: we wait as long as the site asks
                wait = r.headers.get("Retry-After", "60")
                wait = int(wait) if wait.isdigit() else 60
                log.warning("429 Too Many Requests on %s -> waiting %d s", url, min(wait, 120))
                time.sleep(min(wait, 120))
                continue
            if r.status_code >= 500:                              # server problem: try again later
                log.warning("%s: server error %d (try %d)", url, r.status_code, attempt)
                time.sleep(5 * attempt)
                continue
            if r.status_code != 200:                              # 403, 404 ...: the caller switches to plan B
                log.info("%s -> %d", r.url, r.status_code)
                return None

            if self.save_raw:
                self.save_raw(self.site, r)
            return r

        log.error("%s: giving up after %d tries", url, self.tries)
        return None
