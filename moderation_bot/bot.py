"""Conservative, report-first language moderation for Mara Kyhbu."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import http.cookiejar
import http.client
import json
import os
from pathlib import Path
import re
import socket
import ssl
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

API = "https://marakyhbu.org/w/api.php"
UA = "MaraKyhbuLanguageBot/0.1 (https://github.com/laiteichozah/MaraKyhbu)"
GRACE = timedelta(days=7)
MARKER = re.compile(r"<!-- MaraLanguageBot:v1:(\d+):(\d+):([0-9a-f]{64}) -->")
NOTICE = (
    "'''Translation requested:''' This article appears to be predominantly "
    "in English or Burmese. Please translate the article into Mara within "
    "seven days of this notice. If it remains predominantly in another "
    "language, it may be moved to Draft; its revision history will be "
    "preserved. If this notice is incorrect, please contact an administrator."
)
NOTICE_BLOCK = re.compile(r"<!-- MaraLanguageBot notice begin -->.*?<!-- MaraLanguageBot notice end -->\s*", re.S)
EXEMPT = {"hmia pi", "hmia tôhpipa"}
MARA = set("zy zydua liata mawh byhnâ piepasaituhpa ngiahpa patlôsa chô sy".split())
ENGLISH = set(
    "the and is are was were of to in on for with as at by from that this "
    "these those an be been being have has had can could would should will "
    "their its they them he she his her which who whom what where when "
    "why how not but or if there through during between also into about "
    "such than because while after before each over under".split()
)
BURMESE = ("သည်", "သော", "ဖြစ်", "နှင့်", "ကို", "မှာ", "၏", "များ",
           "အတွက်", "ပေး", "တို့", "ရှိ", "များကို", "သည့်")


class BotError(Exception):
    """Sanitized operational failure; diagnostic fields never contain response text."""
    def __init__(self, message, diagnostic="policy-stop", retry_after=None):
        super().__init__(message)
        self.diagnostic = diagnostic
        self.retry_after = retry_after


def request_stage(params):
    """Use only fixed diagnostic labels; never report query arguments."""
    if params.get("meta") == "siteinfo":
        return "siteinfo"
    if params.get("generator") == "allpages":
        return "article-scan"
    if params.get("meta") == "tokens":
        return "token"
    if params.get("meta") == "userinfo":
        return "account-check"
    if params.get("action") in {"login", "edit", "move"}:
        return params["action"]
    return "query"


def retry_delay(headers, default):
    """Respect a server retry instruction; never shorten a long requested wait."""
    value = headers.get("Retry-After") if headers else None
    if value is None:
        return default
    if value.isascii() and value.isdecimal() and len(value) <= 8:
        return max(default, int(value))
    # Unknown/date-form or impractically large instruction: stop this run safely.
    return None


def network_failure(reason, stage):
    if isinstance(reason, ssl.SSLError):
        return BotError("TLS verification/connection failed.", stage + ":tls")
    if isinstance(reason, socket.gaierror):
        delay = 2 if reason.errno == socket.EAI_AGAIN else None
        return BotError("DNS lookup failed.", stage + ":dns", delay)
    if isinstance(reason, (TimeoutError, socket.timeout)):
        return BotError("Connection timed out.", stage + ":timeout", 2)
    if isinstance(reason, (ConnectionError, http.client.IncompleteRead)):
        return BotError("Network connection interrupted.", stage + ":connection", 2)
    return BotError("Wiki network request failed.", stage + ":network")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def normalize_title(title):
    return unicodedata.normalize("NFC", title).replace("_", " ").strip().casefold()


def remove_nested(text, opening, closing):
    """Remove balanced nested markup or return None for ambiguous syntax."""
    result, depth, i = [], 0, 0
    while i < len(text):
        if text.startswith(opening, i):
            depth += 1
            if depth == 1:
                result.append(" ")
            i += len(opening)
        elif text.startswith(closing, i):
            if not depth:
                return None
            depth -= 1
            i += len(closing)
        else:
            if not depth:
                result.append(text[i])
            i += 1
    return "".join(result) if depth == 0 else None


def prose(wikitext):
    """Extract only ordinary prose; ambiguity is never grounds for action."""
    if len(wikitext) > 300_000:
        return None
    text = NOTICE_BLOCK.sub(" ", wikitext)
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    if "<!--" in text:
        return None
    text = re.sub(r"<ref\b[^>]*?/\s*>", " ", text, flags=re.I)
    for tag in ("ref", "blockquote", "q", "gallery", "math", "code", "pre", "nowiki", "syntaxhighlight", "poem", "score", "mapframe"):
        text = re.sub(r"<" + tag + r"\b[^>]*>.*?</" + tag + r"\s*>", " ", text, flags=re.I | re.S)
        if re.search(r"<" + tag + r"\b", text, flags=re.I):
            return None
    for opening, closing in (("{{", "}}"), ("{|", "|}")):
        text = remove_nested(text, opening, closing)
        if text is None:
            return None
    text = re.split(
        r"(?im)^\s*={2,6}\s*(?:references|notes|external links|further reading|bibliography|citations|ကိုးကားချက်များ)\s*={2,6}\s*$",
        text, maxsplit=1,
    )[0]
    text = re.sub(r"\[\[(?:file|image|category|hmia|category talk):.*?\]\]", " ", text, flags=re.I | re.S)
    text = re.sub(r"\[\[([^\[\]]+)\]\]", lambda m: m.group(1).rsplit("|", 1)[-1], text)
    if "[[" in text or "]]" in text:
        return None
    text = re.sub(r"\[https?://[^\]]*\]", " ", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r'“[^”]*”|"[^"\n]*"|‘[^’]*’', " ", text)
    text = re.sub(r"(?m)^\s*[=*#;:|].*$", " ", text)
    return unicodedata.normalize("NFC", text)


def classify(wikitext):
    text = prose(wikitext)
    if text is None:
        return "review"
    words = re.findall(r"[a-zA-ZÂâÔô]+", text.casefold())
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return "skip"
    # We favor false negatives over falsely flagging a Mara-language article.
    if set(words) & MARA or any(c in text for c in "âÂôÔ"):
        return "review"
    counts = Counter(words)
    en_count = sum(counts[w] for w in ENGLISH)
    en_distinct = sum(w in counts for w in ENGLISH)
    mm_count = sum("\u1000" <= c <= "\u109f" for c in letters)
    latin_count = sum(c.isascii() and c.isalpha() for c in letters)
    if mm_count >= 250 and mm_count / len(letters) >= .96:
        mm_unique = sum(p in text for p in BURMESE)
        mm_total = sum(text.count(p) for p in BURMESE)
        if mm_unique >= 8 and mm_total >= 15:
            return "burmese"
    if (len(words) >= 100 and latin_count / len(letters) >= .98
        and en_count / len(words) >= .25 and en_distinct >= 16
        and sum(counts[w] for w in ("the", "of", "and", "is", "was", "are", "were", "with")) >= 20):
        return "english"
    return "review"


@dataclass(frozen=True)
class Page:
    id: int
    title: str
    revision: int
    timestamp: str
    content: str
    ns: int = 0
    protected: bool = False
    redirect: bool = False
    model: str = "wikitext"


def signature(pageid, timestamp, secret):
    return hmac.new(secret, f"v1:{pageid}:{timestamp}".encode(), hashlib.sha256).hexdigest()


def make_notice(pageid, now, secret):
    issued = int(now.timestamp())
    return (
        "<!-- MaraLanguageBot notice begin -->\n"
        + f"<!-- MaraLanguageBot:v1:{pageid}:{issued}:{signature(pageid, issued, secret)} -->\n"
        + f'<div class="mw-message-box mw-message-box-warning">{NOTICE} '
        + f"Notice date (UTC): {now.date().isoformat()}.</div>\n"
        + "<!-- MaraLanguageBot notice end -->\n\n"
    )


def decide(page, now, secret, mainpage):
    if (page.ns != 0 or page.redirect or page.protected or page.model != "wikitext"
        or normalize_title(page.title) in EXEMPT | {normalize_title(mainpage)}
        or not page.id or not page.revision):
        return "skip"
    language = classify(page.content)
    marks = MARKER.findall(page.content)
    any_mark = "MaraLanguageBot" in page.content
    if language not in {"english", "burmese"}:
        # A translation or mixed-language edit must not trigger a move.
        return "review-notice" if any_mark else language
    if not any_mark:
        return "notice-" + language
    if (len(marks) != 1 or page.content.count("<!-- MaraLanguageBot notice begin -->") != 1
        or page.content.count("<!-- MaraLanguageBot notice end -->") != 1
        or not secret):
        return "review-notice"
    pid, issued, mac = marks[0]
    if int(pid) != page.id or not hmac.compare_digest(mac, signature(page.id, int(issued), secret)):
        return "review-notice"
    try:
        date = datetime.fromtimestamp(int(issued), tz=timezone.utc)
    except (ValueError, OverflowError, OSError):
        return "review-notice"
    if date > now:
        return "review-notice"
    return "draft-eligible" if now - date >= GRACE else "waiting"


class Wiki:
    def __init__(self):
        self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(NoRedirect(), urllib.request.HTTPCookieProcessor(self.cookies))
        self.account = None
        self.csrf = None

    def request(self, params, *, post=False):
        values = dict(params, format="json", formatversion="2", maxlag="5")
        if self.account:
            values.update(assertuser=self.account)
            values["assert"] = "user"
        encoded = urllib.parse.urlencode(values).encode()
        url = API if post else API + "?" + encoded.decode()
        req = urllib.request.Request(url, data=encoded if post else None, headers={"User-Agent": UA})
        stage = request_stage(params)
        attempts = 3 if not post and params.get("action") == "query" else 1
        for attempt in range(attempts):
            try:
                return self._request_once(req, stage)
            except BotError as exc:
                if attempt + 1 >= attempts or exc.retry_after is None or exc.retry_after > 30:
                    raise
                delay = max(exc.retry_after, 2 ** (attempt + 1))
                print(f"Read-only retry after {exc.diagnostic} ({attempt + 2}/{attempts}).", file=sys.stderr)
                time.sleep(delay)

    def _request_once(self, req, stage):
        try:
            with self.opener.open(req, timeout=40) as response:
                headers = response.headers
                if headers.get("cf-mitigated", "").casefold() == "challenge":
                    raise BotError("Edge challenge; no bypass attempted.", stage + ":edge-challenge")
                body = response.read(12_000_001)
        except urllib.error.HTTPError as exc:
            # Report status only; no headers, redirects, URL, response text, or exception payload.
            status = exc.code if isinstance(exc.code, int) and 100 <= exc.code <= 599 else 0
            challenge = exc.headers and exc.headers.get("cf-mitigated", "").casefold() == "challenge"
            diagnostic = f"{stage}:http-{status}" + ("-edge-challenge" if challenge else "")
            # Diagnostic branch only: log a strictly validated public Cloudflare request ID.
            # Never print cookies, authorization, client IP, or arbitrary response content.
            if status == 403 and challenge:
                ray = exc.headers.get("cf-ray", "")
                if re.fullmatch(r"[0-9a-fA-F]{16,32}(?:-[A-Z]{3})?", ray):
                    print(f"Cloudflare diagnostic Ray ID: {ray}", file=sys.stderr)
            delay = retry_delay(exc.headers, 2) if status in {408, 429, 500, 502, 503, 504} and not challenge else None
            exc.close()
            raise BotError("Wiki HTTP error; stopped safely.", diagnostic, delay) from None
        except urllib.error.URLError as exc:
            raise network_failure(exc.reason, stage) from None
        except (TimeoutError, ConnectionError, OSError, http.client.IncompleteRead) as exc:
            raise network_failure(exc, stage) from None
        if len(body) > 12_000_000:
            raise BotError("Wiki response exceeds size limit.", stage + ":response-size")
        try:
            data = json.loads(body)
        except (ValueError, UnicodeDecodeError):
            raise BotError("Wiki returned a non-JSON response.", stage + ":non-json") from None
        if not isinstance(data, dict):
            raise BotError("Wiki response was not a JSON object.", stage + ":invalid-json")
        if "error" in data:
            error = data["error"]
            code = error.get("code") if isinstance(error, dict) else None
            # Only known public MediaWiki error identifiers are permitted in logs.
            known = {"maxlag", "ratelimited", "readonly", "permissiondenied", "readapidenied",
                     "invalidparammix", "rvmultpages", "badtoken", "assertuserfailed", "badvalue",
                     "internal_api_error_DBConnectionError", "internal_api_error_DBQueryError"}
            safe_code = code if isinstance(code, str) and code in known else "other"
            delay = retry_delay(headers, 5) if safe_code in {"maxlag", "ratelimited", "internal_api_error_DBConnectionError"} else None
            raise BotError("Wiki API returned an error.", f"{stage}:api-{safe_code}", delay)
        return data

    def site(self):
        q = self.request({"action": "query", "meta": "siteinfo", "siprop": "general|namespaces"})["query"]
        return q["general"]["mainpage"], q["namespaces"]

    def login(self, name, password, account, require_move):
        token = self.request({"action": "query", "meta": "tokens", "type": "login"})["query"]["tokens"]["logintoken"]
        result = self.request({"action": "login", "lgname": name, "lgpassword": password, "lgtoken": token}, post=True)
        if result.get("login", {}).get("result") != "Success":
            raise BotError("Bot account authentication failed.")
        self.account = account
        info = self.request({"action": "query", "meta": "userinfo", "uiprop": "groups|rights"})["query"]["userinfo"]
        rights = set(info.get("rights", []))
        if (info.get("name") != account or "bot" not in info.get("groups", [])
            or "edit" not in rights or (require_move and "move" not in rights)
            or "sysop" in info.get("groups", [])):
            raise BotError("Use a dedicated bot-only account with the required rights.")
        self.csrf = self.request({"action": "query", "meta": "tokens"})["query"]["tokens"]["csrftoken"]

    @staticmethod
    def to_page(row):
        rev = (row.get("revisions") or [{}])[0]
        slot = rev.get("slots", {}).get("main", {})
        if "content" not in slot:
            return None
        return Page(row["pageid"], row["title"], rev["revid"], rev["timestamp"], slot["content"],
                    row["ns"], bool(row.get("protection")), bool(row.get("redirect")),
                    slot.get("contentmodel", row.get("contentmodel", "")))

    def pages(self, limit):
        params = {"action": "query", "generator": "allpages", "gapnamespace": 0,
                  "gapfilterredir": "nonredirects", "gaplimit": 50,
                  "prop": "info|revisions", "inprop": "protection",
                  "rvprop": "ids|timestamp|content|contentmodel", "rvslots": "main"}
        pages = []
        while True:
            result = self.request(params)
            for row in result.get("query", {}).get("pages", []):
                page = self.to_page(row)
                if page:
                    pages.append(page)
            if len(pages) > limit or (len(pages) >= limit and "continue" in result):
                raise BotError("Page limit exceeded; increase the limit before proceeding.")
            if "continue" not in result:
                return pages
            params.update(result["continue"])
            time.sleep(.5)

    def latest(self, pageid):
        result = self.request({"action": "query", "pageids": pageid, "prop": "info|revisions",
                               "inprop": "protection", "rvprop": "ids|timestamp|content|contentmodel",
                               "rvslots": "main", "rvlimit": 1})
        rows = result.get("query", {}).get("pages", [])
        return self.to_page(rows[0]) if rows else None

    def notice(self, page, now, secret):
        result = self.request({"action": "edit", "pageid": page.id, "baserevid": page.revision,
                               "text": make_notice(page.id, now, secret) + page.content,
                               "summary": "Request translation into Mara (seven-day grace period)",
                               "nocreate": 1, "notminor": 1, "watchlist": "nochange", "bot": 1,
                               "token": self.csrf}, post=True)
        if result.get("edit", {}).get("result") != "Success":
            raise BotError("Notice edit not confirmed.")

    def move(self, page, draft_prefix):
        # MediaWiki's move endpoint does not support compare-and-swap.
        # This call is used ONLY after an administrator authorizes an exact revision.
        target = draft_prefix + ":" + page.title
        rows = self.request({"action": "query", "titles": target})["query"]["pages"]
        if len(rows) != 1 or not rows[0].get("missing"):
            raise BotError("Draft title already exists; stopped.")
        latest = self.latest(page.id)
        if not latest or latest.revision != page.revision or latest.title != page.title:
            raise BotError("Article changed since review; stopped.")
        result = self.request({"action": "move", "fromid": page.id, "to": target,
                               "reason": "Seven-day translation grace period expired; administrator-approved draft move",
                               "movetalk": 1, "watchlist": "nochange", "token": self.csrf}, post=True)
        if "move" not in result:
            raise BotError("Draft move not confirmed.")


def run(wiki, *, mode, secret, account="", username="", password="", page_limit=500,
        approvals=None, now=None, max_actions=3):
    now = now or datetime.now(timezone.utc)
    mainpage, namespaces = wiki.site()
    if mode not in {"report", "notice", "moderate"}:
        raise BotError("Unknown or disabled operating mode.")
    draft = None
    if mode == "moderate":
        candidates = [n for n in namespaces.values() if n.get("canonical") == "Draft" and n["id"] >= 100]
        if len(candidates) != 1:
            raise BotError("A verified Draft namespace is required.")
        draft = candidates[0]["name"]
        if not approvals:
            raise BotError("Draft moves require an approved page ID and exact current revision.")
    if mode != "report":
        if len(secret) < 32 or not all((account, username, password)):
            raise BotError("Dedicated account credentials and a 32-byte notice signing secret required.")
        wiki.login(username, password, account, mode == "moderate")
    report = []
    actions = 0
    for page in wiki.pages(page_limit):
        decision = decide(page, now, secret, mainpage)
        report.append({"page_id": page.id, "title": page.title, "revision": page.revision, "decision": decision})
        if mode == "report" or actions >= max_actions:
            continue
        if decision.startswith("notice-") and mode in {"notice", "moderate"}:
            latest = wiki.latest(page.id)
            if latest and latest.revision == page.revision and decide(latest, now, secret, mainpage) == decision:
                wiki.notice(latest, now, secret)
                actions += 1
                report[-1]["action"] = "notice"
                time.sleep(1)
        elif decision == "draft-eligible" and mode == "moderate" and approvals.get(str(page.id)) == page.revision:
            latest = wiki.latest(page.id)
            if latest and latest.revision == page.revision and decide(latest, now, secret, mainpage) == decision:
                wiki.move(latest, draft)
                actions += 1
                report[-1]["action"] = "moved"
                time.sleep(1)
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["report", "notice", "moderate"], default="report")
    parser.add_argument("--report-file", type=Path, help="Local admin-only JSON (never upload publicly).")
    parser.add_argument("--page-limit", type=int, default=500)
    parser.add_argument("--approvals", type=Path, help="Private JSON mapping page IDs to reviewed revision IDs.")
    args = parser.parse_args()
    try:
        approvals = json.loads(args.approvals.read_text()) if args.approvals else {}
        if not isinstance(approvals, dict) or any(not k.isdecimal() or type(v) is not int for k,v in approvals.items()):
            raise BotError("Invalid approval file.")
        report = run(Wiki(), mode=args.mode, secret=os.environ.get("MARA_NOTICE_SECRET", "").encode(),
                     account=os.environ.get("MARA_BOT_ACCOUNT", ""),
                     username=os.environ.get("MARA_BOT_LOGIN", ""),
                     password=os.environ.get("MARA_BOT_PASSWORD", ""),
                     page_limit=args.page_limit, approvals=approvals)
        if args.report_file:
            # The report contains page titles and IDs. Keep it local and private.
            fd = os.open(args.report_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(report, f, ensure_ascii=False, indent=2)
        print(json.dumps({"mode": args.mode, "decisions": dict(Counter(r["decision"] for r in report)),
                          "actions": dict(Counter(r["action"] for r in report if "action" in r))}))
    except BotError as exc:
        # The diagnostic consists exclusively of fixed labels and allowlisted codes.
        print(f"Moderation run stopped safely ({exc.diagnostic}).", file=sys.stderr)
        return 1
    except (KeyError, ValueError, TypeError, OSError):
        print("Moderation run stopped safely (configuration-or-api-shape).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
