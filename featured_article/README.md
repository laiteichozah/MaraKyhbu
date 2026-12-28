# Daily featured article (read-only prototype)

This is a separate prototype for Mara Kyhbu. **It does not edit the wiki, review revisions, create templates, enable a daily publishing schedule, or authenticate.** Its one-shot development CI scan makes read-only API calls, prints aggregate counts only, and cannot change articles or the homepage.

```sh
cd featured_article
python3 -m unittest -v
python3 selector.py
# Optional: private candidate proposal, do not commit or upload as CI artifact
python3 selector.py --private-report featured-private.json
```

## Selection policy

1. Enumerate non-redirect articles in namespace 0 through public MediaWiki Action API, fully following API continuation. Fail closed if scan limits or errors make results incomplete.
2. Require FlaggedRevs to report the current revision as stable and reviewed: `flagged.stable_revid == lastrevid == revision.revid`, with no pending change. The existence of a page or a flag on an older revision is insufficient. This is a reviewed/checked status, not independent fact verification. A review can be automatic depending on the site's settings, so calibrate with local editorial policy.
3. Exclude both main-page titles (including configured main page), redirects, unsafe title markup, non-article namespaces, drafts/test/sandbox/stubs/disambiguation/maintenance pages and active translation notices. Category names and template aliases may be local; verify actual Mara maintenance names while evaluating real candidates.
4. Require wikitext, at least 140 words and 550 letters of ordinary prose, two substantive paragraphs, at least three sentence-ending punctuation marks, and at least one nonempty citation. Remove nested templates, tables, quotations and references before scoring prose. Require multiple repeated Mara lexical cues; veto predominantly English, Burmese and uncertain/mixed language. **This is a conservative heuristic, not a trained Mara classifier.** Review a sample of genuine Mara and mixed articles before publishing any automated display. The smoke fixtures are synthetic.
5. Use three quality bands based on length, distinct reference markers and section structure. Higher bands take priority. Within the highest available band, order by verified comparable article-level pageviews (if present); without reliable counts, rotate deterministically by date and page ID among peers. Equal-quality/popularity ties rotate deterministically. A trusted recent-featured history may be passed to `choose()` to exclude recently displayed pages and allow other qualifying articles to appear; one eligible article can repeat. Default selection date is UTC and no history persistence is included in this prototype. Only complete official comparable same-wiki pageviews can break quality ties. Popularity never overrides quality or review requirements.
6. Re-read the selected page immediately before emitting its candidate proposal. If the article changed, the scan fails safely. Output title, page ID, exact reviewed revision and its permanent link. No generated article claims, summaries, or popularity labels.

## Pageviews

Miraheze's public Special:Analytics is based on Matomo, but that does not establish per-article pageview data for this wiki. MediaWiki PageViewInfo only exposes a data backend; it does not collect traffic. The default is **no pageview ranking**. Never interpret absent or null data as zero, infer popularity from revision counters, or retrieve private Matomo analytics credentials.

Only after an administrator confirms this wiki's own official PageViewInfo backend collects per-article pageviews, a trusted runner may use `--verified-local-pageviews`. The selector checks PageViewInfo and supported metric metadata, requests the same seven complete UTC days per candidate, and falls back to deterministic rotation on missing, partial or invalid output. No third-party Wikimedia traffic can be substituted.

The one-shot CI probe runs only in the development branch; it verifies aggregate live metadata if the public API is accessible. A failed scan isn't a zero-candidate result.

## Publication plan (not implemented/enabled here)

Validate siteinfo, the public API, actual FlaggedRevs review semantics and candidates in a private dry-run; review accuracy and localized maintenance categories with a Mara-speaking admin. Then create a dedicated template widget with a stable-revision link and a UTC/local date marker. Embed that template once in the homepage, so the future bot only updates that dedicated widget (never rewrites homepage content or source articles), using a scoped restricted bot account and an edit base-revision compare-and-swap. Preserve template history, prevent duplicate same-day edits, keep a trusted recent-featured-ID ledger, use an agreed timezone (e.g. Asia/Yangon), and recheck each selected article's review/protection/latest revision just before publishing. If no eligible article exists or an API read fails, do not replace a valid existing widget with fabricated text. If an existing linked article becomes unreviewed, withdraw the widget safely only in a separately tested publishing workflow. Never auto-review candidate text. A one-time policy/accuracy validation is required before enabling writers, but article selection itself can be automatic thereafter. No publishing credentials are needed for this branch.

References:
- FlaggedRevs: https://www.mediawiki.org/wiki/Extension:FlaggedRevs#prop=flagged
- MediaWiki Query: https://www.mediawiki.org/wiki/API:Query
- PageViewInfo: https://www.mediawiki.org/wiki/Extension:PageViewInfo
- Miraheze Matomo: https://help.static.wikitide.net/tech-docs/techmatomo/
- MediaWiki bot passwords: https://www.mediawiki.org/wiki/Manual:Bot_passwords
