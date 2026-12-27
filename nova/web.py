"""Websites, searches, YouTube, Wikipedia and weather. None of these need a key."""

import logging
import os
import re
import subprocess
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, quote_plus, urlparse
from xml.etree import ElementTree

import httpx

from . import __version__

log = logging.getLogger("nova.web")
AGENT = {"User-Agent": f"NovaVoiceAssistant/{__version__} (desktop app for students)"}
BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Accept-Language": "en-IN,en;q=0.9"}

SITES = {
    "youtube": "https://www.youtube.com", "youtube music": "https://music.youtube.com", "google": "https://www.google.com",
    "gmail": "https://mail.google.com", "google drive": "https://drive.google.com", "google docs": "https://docs.google.com",
    "google sheets": "https://sheets.google.com", "google slides": "https://slides.google.com",
    "google meet": "https://meet.google.com", "google classroom": "https://classroom.google.com",
    "google maps": "https://www.google.com/maps", "google translate": "https://translate.google.com",
    "google scholar": "https://scholar.google.com", "google colab": "https://colab.research.google.com",
    "google calendar": "https://calendar.google.com", "google photos": "https://photos.google.com",
    "google news": "https://news.google.com", "google forms": "https://forms.google.com", "google keep": "https://keep.google.com",
    "gemini": "https://gemini.google.com", "chatgpt": "https://chatgpt.com", "claude": "https://claude.ai",
    "perplexity": "https://www.perplexity.ai", "copilot": "https://copilot.microsoft.com", "bing": "https://www.bing.com",
    "linkedin": "https://www.linkedin.com", "instagram": "https://www.instagram.com", "facebook": "https://www.facebook.com",
    "whatsapp": "https://web.whatsapp.com", "twitter": "https://x.com", "x": "https://x.com",
    "telegram": "https://web.telegram.org", "reddit": "https://www.reddit.com", "discord": "https://discord.com/app",
    "pinterest": "https://www.pinterest.com", "snapchat": "https://web.snapchat.com", "threads": "https://www.threads.net",
    "quora": "https://www.quora.com", "medium": "https://medium.com", "outlook": "https://outlook.live.com",
    "github": "https://github.com", "gitlab": "https://gitlab.com", "stack overflow": "https://stackoverflow.com",
    "leetcode": "https://leetcode.com", "codechef": "https://www.codechef.com", "codeforces": "https://codeforces.com",
    "hackerrank": "https://www.hackerrank.com", "geeks for geeks": "https://www.geeksforgeeks.org",
    "w3schools": "https://www.w3schools.com", "mdn": "https://developer.mozilla.org", "node js": "https://nodejs.org",
    "python": "https://www.python.org", "npm": "https://www.npmjs.com", "pypi": "https://pypi.org", "kaggle": "https://www.kaggle.com",
    "codepen": "https://codepen.io", "replit": "https://replit.com", "vercel": "https://vercel.com", "figma": "https://www.figma.com",
    "canva": "https://www.canva.com", "notion": "https://www.notion.so", "coursera": "https://www.coursera.org",
    "udemy": "https://www.udemy.com", "edx": "https://www.edx.org", "khan academy": "https://www.khanacademy.org",
    "nptel": "https://nptel.ac.in", "swayam": "https://swayam.gov.in", "digilocker": "https://www.digilocker.gov.in",
    "internshala": "https://internshala.com", "naukri": "https://www.naukri.com", "indeed": "https://in.indeed.com",
    "unacademy": "https://unacademy.com", "physics wallah": "https://www.pw.live", "wolfram alpha": "https://www.wolframalpha.com",
    "wikipedia": "https://www.wikipedia.org", "amazon": "https://www.amazon.in", "flipkart": "https://www.flipkart.com",
    "myntra": "https://www.myntra.com", "meesho": "https://www.meesho.com", "ajio": "https://www.ajio.com",
    "swiggy": "https://www.swiggy.com", "zomato": "https://www.zomato.com", "irctc": "https://www.irctc.co.in",
    "book my show": "https://in.bookmyshow.com", "netflix": "https://www.netflix.com", "prime video": "https://www.primevideo.com",
    "hotstar": "https://www.hotstar.com", "zee5": "https://www.zee5.com", "sony liv": "https://www.sonyliv.com",
    "aha": "https://www.aha.video", "justwatch": "https://www.justwatch.com/in", "imdb": "https://www.imdb.com",
    "spotify": "https://open.spotify.com", "jiosaavn": "https://www.jiosaavn.com", "gaana": "https://gaana.com",
    "cricbuzz": "https://www.cricbuzz.com", "espn cricinfo": "https://www.espncricinfo.com",
}  # fmt: skip
ALIASES = {
    "you tube": "youtube", "yt": "youtube", "jio hotstar": "hotstar", "jiohotstar": "hotstar", "disney hotstar": "hotstar",
    "amazon prime": "prime video", "prime": "prime video", "amazon prime video": "prime video", "chat gpt": "chatgpt",
    "whatsapp web": "whatsapp", "stackoverflow": "stack overflow", "geeksforgeeks": "geeks for geeks", "gfg": "geeks for geeks",
    "leet code": "leetcode", "hacker rank": "hackerrank", "code chef": "codechef", "bookmyshow": "book my show",
    "linked in": "linkedin", "insta": "instagram", "fb": "facebook", "maps": "google maps", "map": "google maps",
    "drive": "google drive", "classroom": "google classroom", "meet": "google meet", "translate": "google translate",
    "docs": "google docs", "sheets": "google sheets", "colab": "google colab", "mail": "gmail", "email": "gmail",
    "nodejs": "node js", "node": "node js", "sonyliv": "sony liv", "saavn": "jiosaavn", "jio saavn": "jiosaavn", "cricinfo": "espn cricinfo",
    "news": "google news", "wiki": "wikipedia", "w3 schools": "w3schools", "calendar": "google calendar",
}  # fmt: skip
SEARCH = {
    "google": "https://www.google.com/search?q={}", "youtube": "https://www.youtube.com/results?search_query={}",
    "wikipedia": "https://en.wikipedia.org/w/index.php?search={}", "amazon": "https://www.amazon.in/s?k={}",
    "flipkart": "https://www.flipkart.com/search?q={}", "github": "https://github.com/search?q={}",
    "stack overflow": "https://stackoverflow.com/search?q={}", "google maps": "https://www.google.com/maps/search/?api=1&query={}",
    "google scholar": "https://scholar.google.com/scholar?q={}", "bing": "https://www.bing.com/search?q={}",
    "netflix": "https://www.netflix.com/search?q={}", "prime video": "https://www.primevideo.com/search?phrase={}",
    "hotstar": "https://www.hotstar.com/in/explore?search_query={}", "spotify": "https://open.spotify.com/search/{}",
    "justwatch": "https://www.justwatch.com/in/search?q={}", "imdb": "https://www.imdb.com/find/?q={}",
    "reddit": "https://www.reddit.com/search/?q={}", "linkedin": "https://www.linkedin.com/search/results/all/?keywords={}",
    "geeks for geeks": "https://www.google.com/search?q=site%3Ageeksforgeeks.org+{}", "udemy": "https://www.udemy.com/courses/search/?q={}",
    "coursera": "https://www.coursera.org/search?query={}", "mdn": "https://developer.mozilla.org/en-US/search?q={}",
    "npm": "https://www.npmjs.com/search?q={}", "pypi": "https://pypi.org/search/?q={}", "google news": "https://news.google.com/search?q={}",
    "youtube music": "https://music.youtube.com/search?q={}", "myntra": "https://www.myntra.com/{}", "google drive": "https://drive.google.com/drive/search?q={}",
    "gmail": "https://mail.google.com/mail/u/0/#search/{}",
}  # fmt: skip
STREAMING = ("netflix", "prime video", "hotstar", "youtube", "zee5", "sony liv", "aha", "justwatch")


def site_name(spoken: str) -> str | None:
    name = re.sub(r"\s+", " ", spoken.lower().strip(" ."))
    name = re.sub(r"^the |\s+(?:website|web site|site|page|dot com|\.com|app|in (?:chrome|the browser))$", "", name).strip()
    name = ALIASES.get(name, name)
    if name in SITES:
        return name
    joined = name.replace(" ", "")
    return next((site for site in SITES if site.replace(" ", "") == joined), None)


def address(spoken: str) -> str | None:
    """'bbc dot com' or 'https://example.org/page' as a web address."""
    text = re.sub(r"\s+dot\s+", ".", spoken.strip().lower() if " dot " in spoken.lower() else spoken.strip())
    text = re.sub(r"\s*(?:website|site)$", "", text)
    if not re.fullmatch(r"(?:https?://)?(?:[\w-]+\.)+[a-z]{2,24}(?::\d+)?(?:[/?#]\S*)?", text, re.I | re.A):
        return None
    return text if re.match(r"https?://", text, re.I) else "https://" + text


def site_in(title: str) -> str | None:
    """The website a page belongs to, from its title."""
    words = re.sub(r"[^a-z0-9]", "", title.lower())
    # Google comes last, because its name is part of many titles.
    return next((site for site in sorted(SEARCH, key=lambda site: (site == "google", -len(site))) if site.replace(" ", "") in words), None)


def site_at(address: str) -> str | None:
    """The website of an address, as a browser shows it: 'flipkart.com/search?q=shoes'."""
    url = urlparse(address if "://" in address else "https://" + address)
    host, best = url.netloc.lower().removeprefix("www.").removeprefix("m."), None
    for site in SEARCH:
        real = urlparse(SITES.get(site, SEARCH[site]))
        name = real.netloc.removeprefix("www.").removeprefix("in.")
        if host == name or host.endswith("." + name) and site != "google":
            path = real.path.rstrip("/")
            if not path:
                best = site if host == name else best or site
            elif url.path.startswith(path) and site in SITES:
                return site
    return best


def search_url(site: str, query: str) -> str:
    return SEARCH[site].format(quote(query) if site in ("spotify", "myntra", "gmail") else quote_plus(query))


def first_result(name: str) -> str:
    """An address that jumps straight to the best match for a website's name."""
    return "https://duckduckgo.com/?q=" + quote_plus("!ducky " + name)


def _chrome() -> str | None:
    for root in ("%ProgramFiles%", "%ProgramFiles(x86)%", "%LocalAppData%"):
        path = os.path.expandvars(root + r"\Google\Chrome\Application\chrome.exe")
        if os.path.isfile(path):
            return path
    return None


def open_url(url: str, new_window: bool = False) -> bool:
    if urlparse(url).scheme not in ("http", "https"):
        return False
    try:
        if chrome := _chrome():
            subprocess.Popen([chrome, "--new-window" if new_window else "--new-tab", url])
            return True
        return webbrowser.open(url)
    except OSError:
        log.exception("Could not open a browser")
        return False


def youtube_video(query: str, number: int = 0) -> str:
    """The address of a matching video, so that it plays at once. Falls back to the results page."""
    results = search_url("youtube", query)
    try:
        page = httpx.get(results, headers=BROWSER, timeout=5, follow_redirects=True).text
        if found := list(dict.fromkeys(re.findall(r'"videoRenderer":\{"videoId":"([\w-]{11})"', page))):
            return f"https://www.youtube.com/watch?v={found[min(number, len(found) - 1)]}"
    except httpx.HTTPError as error:
        log.warning("YouTube search failed: %s", type(error).__name__)
    return results


def _wikipedia(topic: str) -> dict | None:
    api = "https://en.wikipedia.org/w/api.php"
    query = {
        "action": "query", "format": "json", "generator": "search", "gsrsearch": topic, "gsrlimit": 1, "prop": "extracts|pageimages|info",
        "exintro": 1, "explaintext": 1, "exsentences": 4, "piprop": "thumbnail", "pithumbsize": 400, "inprop": "url", "redirects": 1,
    }  # fmt: skip
    answer = httpx.get(api, params=query, headers=AGENT, timeout=6)
    answer.raise_for_status()
    page = next(iter(answer.json().get("query", {}).get("pages", {}).values()), None)
    if not page or not page.get("extract"):
        return None
    return {
        "title": page["title"], "text": page["extract"].strip(), "url": page.get("fullurl", ""),
        "image": page.get("thumbnail", {}).get("source", ""), "source": "Wikipedia",
    }  # fmt: skip


def _duckduckgo(topic: str) -> dict | None:
    query = {"q": topic, "format": "json", "no_html": 1, "skip_disambig": 1}
    answer = httpx.get("https://api.duckduckgo.com/", params=query, headers=AGENT, timeout=6, follow_redirects=True).json()
    text = answer.get("AbstractText") or answer.get("Answer")
    if not text or not isinstance(text, str):
        return None
    return {
        "title": answer.get("Heading") or topic, "text": text, "url": answer.get("AbstractURL", ""), "image": "",
        "source": answer.get("AbstractSource") or "DuckDuckGo",
    }  # fmt: skip


def look_up(topic: str) -> dict | None:
    """A short article about a topic. Raises ConnectionError when no source could be reached."""
    failures = 0
    for source in (_wikipedia, _duckduckgo):
        try:
            if found := source(topic):
                return found
        except (httpx.HTTPError, ValueError) as error:
            failures += 1
            log.warning("%s failed: %s", source.__name__, error)
    if failures == 2:
        raise ConnectionError
    return None


def news(topic: str = "", count: int = 5) -> list[dict]:
    """The latest headlines from Google News for India."""
    place = "hl=en-IN&gl=IN&ceid=IN:en"
    url = f"https://news.google.com/rss/search?q={quote_plus(topic)}&{place}" if topic else f"https://news.google.com/rss?{place}"
    answer = httpx.get(url, headers=AGENT, timeout=8, follow_redirects=True)
    answer.raise_for_status()
    found = []
    for item in ElementTree.fromstring(answer.content).iter("item"):
        title, _, source = (item.findtext("title") or "").rpartition(" - ")
        found.append({"title": title or source, "source": source if title else "", "url": item.findtext("link") or ""})
    return found[:count]


WEATHER = {
    0: "clear sky", 1: "mostly clear", 2: "partly cloudy", 3: "cloudy", 45: "fog", 48: "fog", 51: "light drizzle", 53: "drizzle",
    55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain", 71: "light snow",
    73: "snow", 75: "heavy snow", 77: "snow", 80: "light showers", 81: "showers", 82: "heavy showers", 85: "snow showers",
    86: "snow showers", 95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with hail",
}  # fmt: skip


def weather(city: str) -> dict | None:
    place = httpx.get("https://geocoding-api.open-meteo.com/v1/search", params={"name": city, "count": 1}, headers=AGENT, timeout=6)
    place.raise_for_status()
    if not (found := place.json().get("results")):
        return None
    spot = found[0]
    query = {
        "latitude": spot["latitude"], "longitude": spot["longitude"], "timezone": "auto", "forecast_days": 4,
        "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
    }  # fmt: skip
    answer = httpx.get("https://api.open-meteo.com/v1/forecast", params=query, headers=AGENT, timeout=6)
    answer.raise_for_status()
    now, daily = answer.json()["current"], answer.json()["daily"]
    return {
        "city": spot["name"], "temperature": round(now["temperature_2m"]), "feels": round(now["apparent_temperature"]),
        "humidity": now["relative_humidity_2m"], "wind": round(now["wind_speed_10m"]), "sky": WEATHER.get(now["weather_code"], "mixed"),
        "days": [
            {"date": date, "sky": WEATHER.get(code, "mixed"), "high": round(high), "low": round(low), "rain": rain or 0}
            for date, code, high, low, rain in zip(
                daily["time"], daily["weather_code"], daily["temperature_2m_max"], daily["temperature_2m_min"],
                daily["precipitation_probability_max"], strict=True,
            )
        ],
    }  # fmt: skip


_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="web")


def open_later(find_url, opens=open_url) -> None:
    """Open an address that takes a moment to find, without holding up the answer."""

    def work() -> None:
        try:
            opens(find_url())
        except Exception:
            log.exception("Could not open the address")

    _pool.submit(work)
