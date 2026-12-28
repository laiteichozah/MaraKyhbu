# Mara Kyhbu language moderation bot

**Status: experimental, report-only until a Mara speaker/admin validates the real-wiki results.** No automatic article changes are enabled by this branch or workflow.

The goal is to help editors improve articles in the Mara language, not punish writers. Only public, non-redirect wikitext articles in namespace 0 are considered. Hmia pi, its old compatibility redirect, the configured main page, protected pages, other namespaces, short articles, and uncertain/mixed language cases never receive automatic notices. The detector prefers false negatives: genuine Mara and mixed articles must not be harmed. It excludes templates, references, URLs, quotes and tables, uses conservative English/Burmese language signals, and treats Mara cues as a veto. This is a heuristic, **not a trained Mara language classifier**. Calibrate with actual representative Mara examples before enabling notice mode.

## Try the bot without making changes

Python 3.10+ (stdlib only). From this directory:

```sh
python3 -m unittest -v
python3 bot.py --mode report
# Optional private local review file; must not already exist:
python3 bot.py --mode report --report-file private-review.json
```

The report contains only page ID/title, revision ID and decision, not article body or account credentials. Keep the optional file local and private; do not commit, upload, or publish it. Public CI logs aggregate decision counts only. The API endpoint is set to HTTPS on marakyhbu.org; verify it and host bot-access rules if the API refuses connection.

Decisions:

- `notice-english` / `notice-burmese`: confident heuristic candidate; independently check for genuine foreign-language prose in report mode.
- `review` / `review-notice`: ambiguous, mixed, very short, edited/translated, or notice integrity issue. Admin decides.
- `waiting`: verified signed notice, grace period still active.
- `draft-eligible`: a verified notice is at least seven days old and the latest article still passes the conservative classifier; admin reviews the exact current revision before any move.
- `skip`: exempt, unsupported, or empty.

## Seven-day workflow, with safety gates

1. Run report mode while validating false positives and negatives with Mara speakers. The included fixtures are smoke tests, not language-model evaluation. Verify that the wiki has an actual Draft namespace, a published moderation policy, and permission under the hosting provider's bot policy.
2. Create a dedicated wiki account, grant the minimum bot/edit privileges, and use a restricted [MediaWiki bot password](https://www.mediawiki.org/wiki/Manual:Bot_passwords), **not an administrator account or personal password**. Create credentials manually and keep them in a password manager/runner secrets. Never paste credentials into source, issue, chat, logs or command arguments. Create a separate random signing secret (at least 32 bytes). Back it up privately; losing it means old notices require manual review.
3. Only after review/authorization, set private runner environment variables:
   - MARA_BOT_ACCOUNT: actual dedicated bot account name
   - MARA_BOT_LOGIN: bot-password login (account@app)
   - MARA_BOT_PASSWORD: restricted bot password
   - MARA_NOTICE_SECRET: private random signing secret
4. Run notice mode with those variables in a trusted environment, after checking the report:
   `python3 bot.py --mode notice`
   The bot rechecks the revision right before adding a visible translation notice. The edit API's base revision detects conflicts. It does not duplicate notices. It signs page ID and UTC notice time to prevent ordinary marker tampering. Existing notices with unknown signatures are not actionable. The original content is retained and edits are capped at three per run.
5. For draft moves, review the signed notice and latest article after seven days. An administrator supplies a private JSON mapping of page ID to **exact reviewed revision ID**, e.g. `{"123":456}`. Example:
   `python3 bot.py --mode moderate --approvals private-approved-revisions.json`
   The bot requires the verified Draft namespace and move rights; checks the current revision, language, signed grace period, and destination absence. It moves rather than deletes, retains revision history, leaves the normal redirect and requests the same talk-page move. No delete endpoint exists. The move API has no atomic base-revision condition, so a tiny edit/move race still exists. Do **not** enable unattended mass moves; require administrator approval and review the resulting logs. Edited/fully translated articles and tampered notices are handed back for admin action.

## Scheduling / cost

The included GitHub Actions workflow runs tests on this branch/PR. The hourly UTC schedule (minute 17) only activates once the workflow is on the repository's default branch and Actions is enabled. It stays **read-only**, never gets writer credentials, and runs even when the owner's computer is off. GitHub schedules may be delayed or disabled after inactivity in public repositories; see [scheduled workflow documentation](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule). It is not a guaranteed realtime service. No database, paid LLM, or external language service is required. The current full scan is intentionally bounded to 500 eligible pages and fails closed if the cap is reached; larger wikis need a reviewed incremental/checkpoint design.

For production noticing, use a trusted private scheduled runner with restricted secrets, after a dry-run pilot. Do not insert secrets in the public repo or turn this report workflow into a writing workflow without reviewing the permissions. An administrator should retain the ability to disable the bot immediately. Article deletion is explicitly excluded.

Relevant documentation: [MediaWiki API: Revisions](https://www.mediawiki.org/wiki/API:Revisions), [API: Edit](https://www.mediawiki.org/wiki/API:Edit), [API: Move](https://www.mediawiki.org/wiki/API:Move), [Manual: Creating a bot](https://www.mediawiki.org/wiki/Manual:Creating_a_bot).
