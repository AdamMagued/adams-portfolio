"""Serve the local portfolio preview and refresh public GitHub data on visit."""
import argparse
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
from threading import Lock
from time import time
from urllib.error import URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

DIRECTORY = Path(__file__).resolve().parent
INDEX = DIRECTORY / "index.html"
PR_DATA = re.compile(r'(<script type="application/json" id="color-pr-data">)(.*?)(</script>)', re.S)
STARS_DATA = re.compile(r'(<script type="application/json" id="color-repo-stars">)(.*?)(</script>)', re.S)
ROUTES = {"/", "/open-source", "/internships", "/university-projects", "/about", "/resume"}
ASSETS = {
    "/design.css": "text/css; charset=utf-8",
    "/sidebar-worlds.js": "text/javascript; charset=utf-8",
    "/avidbeam-logo.png": "image/png",
    "/nbk-logo.jpg": "image/jpeg",
    "/daf-logo.png": "image/png",
    "/resume-preview.png": "image/png",
    **{f"/screenshots/{path.name}": "image/png" for path in sorted((DIRECTORY / "screenshots").glob("*.png"))},
    **{f"/repo-avatars/{path.name}": "image/png" for path in sorted((DIRECTORY / "repo-avatars").glob("*.png"))},
}
AUTHOR = "AdamMagued"
EXCLUDED_ORGS = ("Advanced-Computer-Lab-2026",)
EXCLUDED_OWNERS = {AUTHOR.lower(), *(org.lower() for org in EXCLUDED_ORGS)}
SEARCH = " ".join([
    f"is:pr is:merged is:public author:{AUTHOR} -user:{AUTHOR}",
    *(f"-org:{org}" for org in EXCLUDED_ORGS),
])
FIRST_PR_DATE = date(2020, 1, 1)
MAX_SEARCH_RESULTS = 1000
PER_PAGE = 100
MAX_PAGES = MAX_SEARCH_RESULTS // PER_PAGE
CACHE = DIRECTORY / ".github-public-cache.json"
STARS_CACHE = DIRECTORY / ".github-repo-stars.json"
LOCK = Lock()


def _is_external_repo(repo):
    return repo.split("/", 1)[0].lower() not in EXCLUDED_OWNERS


def _filter_external_rows(rows):
    return [row for row in rows if _is_external_repo(row[0])]


def _search_issues_page(query, page, per_page=PER_PAGE):
    params = urlencode({
        "q": query,
        "sort": "created",
        "order": "desc",
        "per_page": per_page,
        "page": page,
    })
    request = Request(
        "https://api.github.com/search/issues?" + params,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "portfolio-local-preview",
        },
    )
    with urlopen(request, timeout=6) as response:
        return json.load(response)


def _record_items(rows, items):
    for item in items:
        repo = item["repository_url"].split("/repos/", 1)[1]
        if not _is_external_repo(repo):
            continue
        number = item["number"]
        merged = item["pull_request"]["merged_at"][:10]
        rows[(repo, number)] = [repo, number, item["title"], merged]


def _collect_window_pages(rows, query, first_page_result, strict_cap=False):
    items = first_page_result.get("items", [])
    _record_items(rows, items)
    if len(items) < PER_PAGE:
        return True
    for page in range(2, MAX_PAGES + 1):
        result = _search_issues_page(query, page, per_page=PER_PAGE)
        if strict_cap and (result.get("incomplete_results") or result.get("total_count", 0) > MAX_SEARCH_RESULTS):
            return False
        page_items = result.get("items", [])
        if not page_items:
            break
        _record_items(rows, page_items)
        if len(page_items) < PER_PAGE:
            break
    return True


def _fetch_date_range(rows, start_day, end_day):
    window_query = f"{SEARCH} merged:{start_day.isoformat()}..{end_day.isoformat()}"
    probe = _search_issues_page(window_query, page=1, per_page=PER_PAGE)
    total = probe["total_count"]
    if total == 0:
        return
    if not probe["incomplete_results"] and total <= MAX_SEARCH_RESULTS:
        if _collect_window_pages(rows, window_query, probe, strict_cap=(start_day < end_day)):
            return
    if start_day < end_day:
        mid_day = start_day + (end_day - start_day) // 2
        _fetch_date_range(rows, start_day, mid_day)
        _fetch_date_range(rows, mid_day + timedelta(days=1), end_day)
        return
    _collect_window_pages(rows, window_query, probe, strict_cap=False)


def fetch_pull_requests():
    rows = {}
    first = _search_issues_page(SEARCH, page=1, per_page=PER_PAGE)
    total = first["total_count"]
    if not first["incomplete_results"] and total <= MAX_SEARCH_RESULTS:
        if _collect_window_pages(rows, SEARCH, first, strict_cap=True):
            return sorted(rows.values(), key=lambda row: (row[3], row[1]), reverse=True)
    rows.clear()
    _fetch_date_range(rows, FIRST_PR_DATE, date.today())
    return sorted(rows.values(), key=lambda row: (row[3], row[1]), reverse=True)


def cached_rows(embedded):
    with LOCK:
        try:
            data = json.loads(CACHE.read_text())
        except (FileNotFoundError, ValueError):
            data = {"checked": INDEX.stat().st_mtime, "query": SEARCH, "rows": json.loads(embedded)}
        now = time()
        if data.get("query") != SEARCH or now - data.get("checked", 0) >= 86400:
            try:
                data["rows"] = fetch_pull_requests()
                data["query"] = SEARCH
            except (OSError, URLError, ValueError, KeyError, TypeError):
                data["rows"] = _filter_external_rows(data.get("rows", []))
            data["checked"] = now
            CACHE.write_text(json.dumps(data))
            return data["rows"]
        return _filter_external_rows(data.get("rows", []))


def cached_stars(embedded):
    try:
        data = json.loads(STARS_CACHE.read_text())
        stars = data.get("stars", {})
        if isinstance(stars, dict) and stars:
            return stars
    except (FileNotFoundError, ValueError):
        pass
    try:
        return json.loads(embedded)
    except ValueError:
        return {}


def encode_rows(rows):
    return json.dumps(rows, ensure_ascii=False).replace("<", "\\u003c")


class Preview(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path).path.rstrip("/") or "/"
        if path in {"/Adam_Magued_Resume.pdf", "/resume.pdf"}:
            pdf = DIRECTORY / "Adam_Magued_Resume.pdf"
            if not pdf.is_file():
                self.send_error(404)
                return
            body = pdf.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            self.send_header("Content-Disposition", 'inline; filename="Adam_Magued_Resume.pdf"')
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path in ASSETS:
            try:
                body = (DIRECTORY / path[1:]).read_bytes()
            except FileNotFoundError:
                self.send_error(404)
                return
            self.send_body(body, ASSETS[path])
            return
        if path not in ROUTES:
            self.send_error(404)
            return
        html = INDEX.read_text()
        if path in {"/", "/open-source"}:
            html = PR_DATA.sub(lambda match: match[1] + encode_rows(cached_rows(match[2])) + match[3], html, count=1)
            html = STARS_DATA.sub(lambda match: match[1] + encode_rows(cached_stars(match[2])) + match[3], html, count=1)
        self.send_body(html.encode(), "text/html; charset=utf-8")

    def send_body(self, body, content_type):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class ReuseHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    request_queue_size = 128
    daemon_threads = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=4176)
    args = parser.parse_args()
    ReuseHTTPServer(("127.0.0.1", args.port), Preview).serve_forever()
