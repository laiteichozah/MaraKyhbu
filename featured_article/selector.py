"""Read-only candidate selector for Mara Kyhbu's daily featured article.

No edits, authentication, or publishing functions. Candidate output is a private
proposal, not an approval to write to the wiki.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

API = "https://marakyhbu.org/w/api.php"
UA = "MaraKyhbuFeaturedArticle/0.1 (https://github.com/laiteichozah/MaraKyhbu)"
EXCLUDED = {"hmia pi", "hmia tôhpipa", "main page"}
MARA = set("zy zydua liata mawh byhnâ piepasaituhpa ngiahpa patlôsa chô sy reih nata ei eima a vaw ta suh teh".split())
ENGLISH = set("the and is are was were of to in on for with as at by from that this these those an be been have has had their its they them he she his her which who what when why how not but or if during after before into about".split())
MAINTENANCE = re.compile(r"\b(?:draft|sandbox|test(?:ing)?|stub|maintenance|cleanup|work in progress|disambiguation|translation requested|untranslated|needs translation|articles needing|citation needed|unreferenced|no sources|delete|deletion|speedy deletion|incomplete|under construction|pages with script errors)\b", re.I)
UNSAFE_TITLE = re.compile(r"[\x00-\x1f\x7f<>{}\[\]|:#/]")
NAMESPACE_LINK = re.compile(r"\[\[[^\[\]\n]+?:[^\[\]\n]+\]\]", re.I)
URL = re.compile(r"https?://\S+")
WORDS = re.compile(r"[a-zâô]+", re.I)
REF = re.compile(r"<ref(?:\s[^>]*)?>\s*[^<\s].*?</ref\s*>", re.I | re.S)


class ReadError(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class PublicWiki:
    def __init__(self, pause=.4):
        self.opener = urllib.request.build_opener(NoRedirect())
        self.pause = pause

    def query(self, **params):
        """Only anonymous GET queries to the fixed same-wiki API; never POST."""
        query = urllib.parse.urlencode(dict(params, action="query", format="json", formatversion="2", maxlag="5"))
        req = urllib.request.Request(API + "?" + query, headers={"User-Agent": UA, "Accept": "application/json"})
        try:
            with self.opener.open(req, timeout=25) as response:
                raw = response.read(12_000_001)
                if len(raw) > 12_000_000:
                    raise ReadError("API response exceeds bound")
                data = json.loads(raw)
        except urllib.error.HTTPError as exc:
            raise ReadError("Public wiki API HTTP " + str(exc.code)) from exc
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
            raise ReadError("Public wiki API connection or JSON failure") from exc
        if not isinstance(data, dict):
            raise ReadError("Invalid API JSON object")
        if data.get("error"):
            error = data["error"].get("code", "") if isinstance(data["error"], dict) else ""
            tag = error if isinstance(error, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,60}", error) else "unknown"
            raise ReadError("API error code: " + tag)
        if data.get("warnings"):
            groups = data["warnings"]
            groupnames = sorted(k for k in groups if isinstance(k, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,60}", k)) if isinstance(groups, dict) else []
            raise ReadError("API warning module(s): " + (",".join(groupnames) or "unknown"))
        if not isinstance(data.get("query"), dict):
            raise ReadError("Missing query response")
        if self.pause:
            time.sleep(self.pause)
        return data

    def site(self):
        q = self.query(meta="siteinfo", siprop="general|extensions|statistics")["query"]
        g = q.get("general", {})
        if not g.get("mainpage") or not g.get("sitename") or not isinstance(q.get("extensions"), list):
            raise ReadError("Cannot establish wiki metadata")
        if "FlaggedRevs" not in {e.get("name") for e in q["extensions"]}:
            raise ReadError("FlaggedRevs unavailable; reviewed current revisions cannot be established")
        return q

    def pages(self, cap=500):
        # First enumerate IDs. Keep this separate from revisions so each batch
        # retrieves exactly one latest revision per page, without rvlimit.
        ids, seen, continuation = [], set(), {}
        while True:
            data = self.query(list="allpages", apnamespace=0, apfilterredir="nonredirects", aplimit=100, **continuation)
            rows = data["query"].get("allpages")
            if not isinstance(rows, list):
                raise ReadError("Incomplete article list")
            for row in rows:
                pid = row.get("pageid")
                if type(pid) is not int or pid <= 0 or pid in seen or row.get("ns") != 0:
                    raise ReadError("Unexpected article enumeration")
                ids.append(pid)
                seen.add(pid)
                if len(ids) > cap:
                    raise ReadError("Article scan cap exceeded; ranking would be incomplete")
            continuation = data.get("continue")
            if not continuation:
                break
            if len(ids) >= cap:
                raise ReadError("Article scan cap exceeded; ranking would be incomplete")
            if not isinstance(continuation, dict) or not continuation.get("apcontinue"):
                raise ReadError("Unexpected allpages continuation")

        for start in range(0, len(ids), 10):
            batch = ids[start:start+10]
            merged, continuation, previous = {}, {}, set()
            # Categories may paginate separately. Merge by pageid, and require a
            # consistent latest/stable revision across every chunk.
            for attempt in range(100):
                data = self.query(pageids="|".join(map(str, batch)), prop="info|flagged|revisions|categories|pageprops",
                                  rvprop="ids|timestamp|content|contentmodel", rvslots="main",
                                  cllimit="max", ppprop="disambiguation", **continuation)
                rows = data["query"].get("pages")
                if not isinstance(rows, list):
                    raise ReadError("Incomplete page details")
                for row in rows:
                    pid = row.get("pageid")
                    if pid not in batch:
                        # A vanished page is an uncertain scan; do not rank.
                        raise ReadError("Article changed or vanished during scan")
                    old = merged.get(pid)
                    if old is None:
                        merged[pid] = row
                    else:
                        for key in ("lastrevid", "flagged", "revisions", "ns", "title", "redirect", "missing", "pagelanguage", "contentmodel", "pageprops"):
                            if key in old and key in row and old[key] != row[key]:
                                raise ReadError("Article metadata changed during scan")
                            if key not in old and key in row:
                                old[key] = row[key]
                        old.setdefault("categories", []).extend(row.get("categories", []))
                continuation = data.get("continue")
                if not continuation:
                    break
                signature = json.dumps(continuation, sort_keys=True)
                if signature in previous:
                    raise ReadError("Repeated API continuation")
                previous.add(signature)
            else:
                raise ReadError("Category continuation cap exceeded")
            if set(merged) != set(batch):
                raise ReadError("Article batch incomplete")
            yield from (merged[pid] for pid in batch)

    def latest(self, pageid):
        # Re-read winner, including categories, to reject any changed or newly
        # unreviewed revision. If category continuation appears, fail closed.
        data = self.query(pageids=pageid, prop="info|flagged|revisions|categories|pageprops",
                          rvprop="ids|timestamp|content|contentmodel", rvslots="main",
                          cllimit="max", ppprop="disambiguation")
        if data.get("continue"):
            raise ReadError("Cannot fully recheck selected article")
        rows = data["query"].get("pages", [])
        if len(rows) != 1 or rows[0].get("pageid") != pageid:
            raise ReadError("Selected article no longer available")
        return rows[0]

    def pageviews(self, candidates, site, today):
        """Only called when an administrator independently verified the
        provider is collecting this wiki's own article-level pageviews.
        All candidates need comparable data for the same 7 complete UTC days.
        Failure/missing data is not zero views; disable metric entirely.
        """
        extensions = {e.get("name") for e in site.get("extensions", [])}
        general = site.get("general", {})
        metrics = general.get("pageviewservice-supported-metrics", {})
        if ("PageViewInfo" not in extensions or not isinstance(metrics, dict)
                or not isinstance(metrics.get("pageviews"), list) or "pageviews" not in metrics["pageviews"]):
            return None
        expected = {(today - timedelta(days=i)).isoformat().replace("-", "") for i in range(1, 8)}
        totals = {}
        try:
            for i in range(0, len(candidates), 10):
                batch = candidates[i:i+10]
                data = self.query(pageids="|".join(str(c.pageid) for c in batch), prop="pageviews",
                                  pvipdays=8, pvipmetric="pageviews")
                if data.get("continue"):
                    return None
                for row in data["query"].get("pages", []):
                    pid, daily = row.get("pageid"), row.get("pageviews")
                    if pid not in {c.pageid for c in batch} or not isinstance(daily, dict) or pid in totals:
                        return None
                    normal = {str(k).replace("-", ""): v for k, v in daily.items()}
                    if not expected.issubset(normal) or any(type(normal[d]) is not int or normal[d] < 0 for d in expected):
                        return None
                    totals[pid] = sum(normal[d] for d in expected)
            return totals if set(totals) == {c.pageid for c in candidates} else None
        except ReadError:
            return None


def titlekey(text):
    return unicodedata.normalize("NFC", text).replace("_", " ").strip().casefold()


def strip_nested(text, opening, closing):
    output, depth, i = [], 0, 0
    while i < len(text):
        if text.startswith(opening, i):
            depth += 1
            if depth == 1:
                output.append(" ")
            i += len(opening)
        elif text.startswith(closing, i):
            if not depth:
                return None
            depth -= 1
            i += len(closing)
        else:
            if not depth:
                output.append(text[i])
            i += 1
    return "".join(output) if depth == 0 else None


def plain_prose(source):
    """Conservative heuristic; omit templates, citations, quotes and tables."""
    if len(source) > 300_000:
        return None
    text = re.sub(r"<!--.*?-->", " ", source, flags=re.S)
    if "<!--" in text:
        return None
    for tag in ("ref", "blockquote", "q", "gallery", "math", "code", "pre", "nowiki", "syntaxhighlight", "poem", "score", "mapframe"):
        text = re.sub(r"<"+tag+r"\b[^>]*?/\s*>", " ", text, flags=re.I)
        text = re.sub(r"<"+tag+r"\b[^>]*>.*?</"+tag+r"\s*>", " ", text, flags=re.I | re.S)
        if re.search(r"<"+tag+r"\b", text, flags=re.I):
            return None
    for op, cl in (("{{","}}"), ("{|","|}")):
        text = strip_nested(text, op, cl)
        if text is None:
            return None
    text = NAMESPACE_LINK.sub(" ", text)
    text = re.sub(r"\[\[([^\[\]]+)\]\]", lambda m: m.group(1).rsplit("|", 1)[-1], text)
    if "[[" in text or "]]" in text:
        return None
    text = re.sub(r"\[https?://[^\]]*\]", " ", text)
    text = URL.sub(" ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r'“[^”]*”|"[^"\n]*"|‘[^’]*’', " ", text)
    text = re.sub(r"(?m)^\s*[=*#;:|].*$"," ",text)
    return unicodedata.normalize("NFC", text)


@dataclass(frozen=True)
class Candidate:
    pageid: int
    title: str
    revision: int
    words: int
    citation_count: int
    sections: int
    quality: int


def assess(row, mainpage):
    """Returns a candidate or a safe rejection reason, never article text."""
    title, pid = row.get("title", ""), row.get("pageid")
    if not isinstance(title, str) or not title.strip() or type(pid) is not int or pid <= 0:
        return None, "invalid"
    if (row.get("ns") != 0 or "redirect" in row or "missing" in row or "invalid" in row
            or titlekey(title) in EXCLUDED | {titlekey(mainpage)}
            or ":" in title or MAINTENANCE.search(titlekey(title)) or UNSAFE_TITLE.search(title)):
        return None, "excluded"
    if "disambiguation" in row.get("pageprops", {}):
        return None, "maintenance"
    cats = row.get("categories", [])
    if not isinstance(cats, list) or any(not isinstance(c.get("title"), str) or MAINTENANCE.search(c["title"]) for c in cats):
        return None, "maintenance"
    revs = row.get("revisions") or []
    if len(revs) != 1:
        return None, "unknown-revision"
    rev = revs[0]
    rid = rev.get("revid")
    flagged = row.get("flagged")
    if (not isinstance(flagged, dict) or type(rid) is not int or rid <= 0
            or rid != row.get("lastrevid") or rid != flagged.get("stable_revid")
            or flagged.get("pending_since")):
        return None, "not-current-reviewed"
    # A stable current revision is checked/approved, not necessarily a
    # formally certified quality article; the editorial filters below apply.
    slot = rev.get("slots", {}).get("main", {})
    text = slot.get("content")
    if slot.get("contentmodel", row.get("contentmodel")) != "wikitext" or not isinstance(text, str):
        return None, "unknown-content"
    if row.get("pagelanguage") not in (None, "mrh"):
        return None, "language-uncertain"
    # Do not select active moderation notices, redirects, drafts / maintenance.
    if ("maralanguagebot" in text.casefold() or re.search(r"(?im)^\s*#redirect\b", text)
            or any(MAINTENANCE.search(m) for m in re.findall(r"\{\{\s*([^|}\n]+)", text))):
        return None, "maintenance"
    prose = plain_prose(text)
    if prose is None:
        return None, "markup-uncertain"
    words = WORDS.findall(prose.casefold())
    letters = [c for c in prose if c.isalpha()]
    if len(words) < 140 or len(letters) < 550:
        return None, "short"
    counts = Counter(words)
    cues = sum(counts[w] for w in MARA)
    distinct = sum(w in counts for w in MARA)
    en = sum(counts[w] for w in ENGLISH)
    mm = sum("\u1000" <= c <= "\u109f" for c in letters)
    latin = sum(c.isascii() or c in "âÂôÔ" for c in letters)
    # Positive, repeated distinctive cues required; English and Burmese veto
    # mixed/uncertain cases. A page language setting alone is never sufficient.
    if (distinct < 5 or cues < 14 or cues / len(words) < .065 or en / len(words) >= .16
            or mm / len(letters) > .025 or latin / len(letters) < .92):
        return None, "language-uncertain"
    # Require more than a word list, boilerplate or a single stub; citations or
    # links aren't independently fact-checked, merely evidence of structure.
    paragraphs = [p for p in re.split(r"\n\s*\n", prose) if len(WORDS.findall(p)) >= 20]
    sentences = len(re.findall(r"[.!?](?:\s|$)", prose))
    citations = len(set(m.group(0).strip() for m in REF.finditer(text)))
    sections = len(re.findall(r"(?m)^\s*={2,5}[^=\n].*?={2,5}\s*$", text))
    if len(paragraphs) < 2 or sentences < 3 or citations < 1:
        return None, "insufficient-structure"
    quality = 1 + int(len(words) >= 260 and citations >= 2) + int(len(words) >= 500 and citations >= 3 and sections >= 2)
    return Candidate(pid, title, rid, len(words), citations, sections, quality), "eligible"


def choose(candidates, today, views=None, recent=()):
    """Quality is the first gate; popularity never overrides it.
    Choose in highest quality band among not-recently-featured pages. Without
    complete verified pageviews, rotate deterministically by UTC ordinal.
    With real comparable views, rank descending views within the band and use
    deterministic day's rotation amongst equal most-viewed candidates.
    Recent IDs are optional trusted history from the dedicated widget's
    prior successful daily writes -- not arbitrary article content.
    """
    if not candidates:
        return None, "none"
    remaining = [c for c in candidates if c.pageid not in set(recent)] or list(candidates)
    top_quality = max(c.quality for c in remaining)
    pool = [c for c in remaining if c.quality == top_quality]
    verified = isinstance(views, dict) and all(type(views.get(c.pageid)) is int and views[c.pageid] >= 0 for c in candidates)
    if verified:
        largest = max(views[c.pageid] for c in pool)
        pool = [c for c in pool if views[c.pageid] == largest]
        mode = "quality-then-verified-views"
    else:
        mode = "quality-then-daily-rotation"
    pool.sort(key=lambda c: (c.pageid, c.revision))
    return pool[today.toordinal() % len(pool)], mode


def run(wiki, today=None, cap=500, verified_local_pageviews=False):
    today = today or datetime.now(timezone.utc).date()
    site = wiki.site()
    mainpage = site["general"]["mainpage"]
    counts, candidates = Counter(), []
    for row in wiki.pages(cap):
        c, reason = assess(row, mainpage)
        counts[reason] += 1
        if c:
            candidates.append(c)
    views = wiki.pageviews(candidates, site, today) if verified_local_pageviews and candidates else None
    winner, mode = choose(candidates, today, views)
    selected = None
    if winner:
        # A page whose current revision changed, got reclassified, or has
        # pending revisions since the scan is not a safe featured candidate.
        recheck, reason = assess(wiki.latest(winner.pageid), mainpage)
        if recheck != winner:
            raise ReadError("Selected article changed during scan")
        selected = {"pageid": winner.pageid, "title": winner.title,
                    "reviewed_revision": winner.revision,
                    "url": "https://marakyhbu.org/w/index.php?oldid="+str(winner.revision),
                    "quality_band": winner.quality}
    extensions = {e.get("name") for e in site.get("extensions", [])}
    metrics = site["general"].get("pageviewservice-supported-metrics", {})
    return {
        "date_utc": today.isoformat(), "mode": mode, "scanned": sum(counts.values()),
        "eligible": len(candidates), "rejections": dict(counts),
        "local_pageview_backend_verified": views is not None,
        "pageviewinfo_present": "PageViewInfo" in extensions,
        "matomoanalytics_present": "MatomoAnalytics" in extensions,
        "reported_pageview_metric": isinstance(metrics, dict) and isinstance(metrics.get("pageviews"), list) and "pageviews" in metrics["pageviews"],
        "selected": selected, "write_actions": 0
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--page-cap", type=int, default=500)
    parser.add_argument("--private-report", type=Path, help="New private JSON file, never public CI artifact")
    parser.add_argument("--verified-local-pageviews", action="store_true",
                        help="Only after confirming this wiki's PageViewInfo backend's own article-level data")
    args = parser.parse_args()
    if not 1 <= args.page_cap <= 2000:
        parser.error("--page-cap must be 1 to 2000")
    try:
        result = run(PublicWiki(), cap=args.page_cap, verified_local_pageviews=args.verified_local_pageviews)
        if args.private_report:
            fd = os.open(args.private_report, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
        # CI logs contain aggregate counts only, not titles/content or IDs.
        summary = {k: v for k, v in result.items() if k != "selected"}
        print(json.dumps(summary, sort_keys=True))
        return 0
    except ReadError as exc:
        print("Read-only scan stopped safely: "+str(exc)+". Candidate count unavailable; no writes attempted.", file=sys.stderr)
        return 1
    except (KeyError, ValueError, TypeError, AttributeError, OSError):
        print("Read-only scan stopped: unexpected data structure. Candidate count unavailable; no writes attempted.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
