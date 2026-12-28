import unittest
import io
import socket
import urllib.error
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

from bot import (BotError, Page, Wiki, classify, decide, make_notice, run, GRACE)

NOW = datetime(2026, 1, 15, tzinfo=timezone.utc)
SECRET = b"example-test-secret-012345678901234567"
ENGLISH = """
The community library is a public place for people who want to read and learn.
It was founded by the local residents of the town and has been open since its
first year. The library is managed by volunteers, and the books are available
to everyone who lives in the area. They can borrow a book or read it in the
building with their friends. There are also many activities for children and
adults. These activities have been planned by the staff so that everyone can
learn about the history of the area. When the library opens in the morning,
the visitors are welcomed by the staff, who provide information about the
books and the services that are offered to the public. It is a place where
people of all ages can find things to read and learn with others.
"""
BURMESE = """
ဤစာကြည့်တိုက်သည် လူအများအတွက် စာအုပ်များကို ဖတ်ရှုနိုင်သော နေရာဖြစ်သည်။
ဒေသတွင်ရှိသော လူများနှင့် ကျောင်းသားများသည် စာအုပ်များကို ဖတ်ရှုကြသည်။
စာကြည့်တိုက်မှာ စာအုပ်များအပြင် သတင်းအချက်အလက်များလည်း ရှိသည်။
ကျောင်းသားတို့အတွက် လေ့လာသင့်သည့် အကြောင်းအရာများကို စီစဉ်ပေးသည်။
ဒေသ၏ လူမှုဘဝနှင့် ပညာရေးအတွက် အကျိုးရှိသော အစီအစဉ်များ ရှိသည်။
""" * 3
MARA = "A piepasaituhpa zydua chô liata ABEIPA ta amâ ngiahpa byhnâ vaw patlôsa mawh sy!"


def page(content=ENGLISH, **kw):
    return Page(**dict(id=1, title="Example", revision=10, timestamp="2026-01-10T00:00:00Z", content=content) | kw)


class ClassifierTests(unittest.TestCase):
    def test_long_english(self):
        self.assertEqual(classify(ENGLISH), "english")

    def test_long_burmese(self):
        self.assertEqual(classify(BURMESE), "burmese")

    def test_mara_or_mixed(self):
        self.assertEqual(classify(MARA), "review")
        self.assertEqual(classify(ENGLISH + MARA), "review")
        self.assertEqual(classify(BURMESE + MARA), "review")
        self.assertEqual(classify(ENGLISH + BURMESE), "review")

    def test_not_enough_evidence(self):
        self.assertEqual(classify("Albert Einstein was a physicist."), "review")
        self.assertEqual(classify("မြန်မာစကား"), "review")
        self.assertEqual(classify(""), "skip")

    def test_reference_not_article(self):
        self.assertNotEqual(classify(MARA + "<ref>" + ENGLISH + "</ref>"), "english")
        self.assertNotEqual(classify(MARA + "\n== References ==\n" + ENGLISH), "english")
        self.assertNotEqual(classify("{{Infobox|" + ENGLISH + "}}"), "english")
        self.assertNotEqual(classify("{{Infobox|broken" + ENGLISH), "english")
        self.assertNotEqual(classify("<blockquote>" + ENGLISH + "</blockquote>"), "english")

    def test_foreign_proper_names_not_enough(self):
        self.assertEqual(classify("London Paris Rome Tokyo Delhi Mandalay Yangon " * 30), "review")


class PolicyTests(unittest.TestCase):
    def test_scope(self):
        for p in (page(title="Hmia pi"), page(title="Hmia_tôhpipa"), page(title="Other"),
                  page(ns=2), page(ns=14), page(redirect=True), page(protected=True), page(model="json")):
            self.assertEqual(decide(p, NOW, SECRET, "Other"), "skip")

    def test_notice_and_seven_days(self):
        self.assertEqual(decide(page(), NOW, SECRET, "Home"), "notice-english")
        issued = make_notice(1, NOW, SECRET)
        p = page(issued + ENGLISH)
        self.assertEqual(decide(p, NOW + GRACE - timedelta(seconds=1), SECRET, "Home"), "waiting")
        self.assertEqual(decide(p, NOW + GRACE, SECRET, "Home"), "draft-eligible")
        self.assertEqual(decide(p, NOW + GRACE, b"", "Home"), "review-notice")

    def test_tampering_translation_and_future_timestamp(self):
        notice = make_notice(1, NOW, SECRET)
        self.assertEqual(decide(page(notice + MARA), NOW + GRACE, SECRET, "Home"), "review-notice")
        self.assertEqual(decide(page(notice + ENGLISH, id=2), NOW + GRACE, SECRET, "Home"), "review-notice")
        self.assertEqual(decide(page(notice + ENGLISH), NOW - timedelta(seconds=1), SECRET, "Home"), "review-notice")
        self.assertEqual(decide(page(notice + notice + ENGLISH), NOW + GRACE, SECRET, "Home"), "review-notice")


class SafeApiTests(unittest.TestCase):
    def wiki(self, pages):
        w = Mock(spec=Wiki)
        w.site.return_value = ("Home", {"120": {"canonical": "Draft", "id": 120, "name": "Draft"}})
        w.pages.return_value = pages
        w.latest.side_effect = lambda pid: next(p for p in pages if p.id == pid)
        return w

    def test_report_zero_login_writes(self):
        w = self.wiki([page(), page(BURMESE, id=2)])
        report = run(w, mode="report", secret=b"", now=NOW)
        self.assertEqual([r["decision"] for r in report], ["notice-english", "notice-burmese"])
        w.login.assert_not_called()
        w.notice.assert_not_called()
        w.move.assert_not_called()
        w.latest.assert_not_called()

    def test_write_mode_rejects_no_credentials(self):
        w = self.wiki([page()])
        with self.assertRaises(BotError):
            run(w, mode="notice", secret=b"", now=NOW)
        w.login.assert_not_called()
        w.notice.assert_not_called()

    @patch("bot.time.sleep")
    def test_notice_recheck_and_action_limit(self, _):
        pages = [page(id=i, title=str(i)) for i in (1,2,3,4)]
        w = self.wiki(pages)
        run(w, mode="notice", secret=SECRET, account="Bot", username="Bot@moderation",
            password="test", now=NOW, max_actions=2)
        self.assertEqual(w.notice.call_count, 2)
        w.move.assert_not_called()
        self.assertEqual(w.latest.call_count, 2)

    def test_notice_skips_changed_revision(self):
        w = self.wiki([page()])
        w.latest.side_effect = None
        w.latest.return_value = page(MARA, revision=11)
        run(w, mode="notice", secret=SECRET, account="Bot", username="Bot@moderation",
            password="test", now=NOW)
        w.notice.assert_not_called()

    @patch("bot.time.sleep")
    def test_move_only_approved_and_rechecked(self, _):
        notice = make_notice(1, NOW-GRACE, SECRET)
        w = self.wiki([page(notice + ENGLISH)])
        kwargs = dict(mode="moderate", secret=SECRET, account="Bot", username="Bot@moderation",
                      password="test", now=NOW)
        with self.assertRaises(BotError):
            run(w, approvals={}, **kwargs)
        run(w, approvals={"1": 9}, **kwargs)
        w.move.assert_not_called()
        run(w, approvals={"1": 10}, **kwargs)
        w.move.assert_called_once()

    def test_no_draft_no_move(self):
        w = self.wiki([page()])
        w.site.return_value = ("Home", {})
        with self.assertRaises(BotError):
            run(w, mode="moderate", secret=SECRET, account="Bot", username="Bot@moderation",
                password="test", now=NOW, approvals={"1":10})
        w.login.assert_not_called()
        w.move.assert_not_called()

    def test_multi_page_query_uses_latest_revision_mode(self):
        w = Wiki()
        row = {"pageid":1, "title":"Example", "ns":0, "revisions":[
            {"revid":10, "timestamp":"2026-01-10T00:00:00Z",
             "slots":{"main":{"content":ENGLISH,"contentmodel":"wikitext"}}}]}
        other = row | {"pageid": 2, "title": "Example 2"}
        with patch.object(w, "request", return_value={"query":{"pages":[row, other]}}) as request:
            pages = w.pages(500)
            self.assertEqual([p.id for p in pages], [1,2])
            self.assertNotIn("rvlimit", request.call_args.args[0])

    def test_edit_request_uses_base_revision(self):
        w = Wiki()
        w.csrf = "test"
        with patch.object(w, "request", return_value={"edit":{"result":"Success"}}) as request:
            w.notice(page(), NOW, SECRET)
            params = request.call_args.args[0]
            self.assertEqual(params["baserevid"], 10)
            self.assertEqual(params["pageid"], 1)
            self.assertEqual(params["nocreate"], 1)
            self.assertTrue(request.call_args.kwargs["post"])
            self.assertIn(ENGLISH, params["text"])

    def test_move_collision_and_changed_revision(self):
        w = Wiki()
        w.csrf = "test"
        with patch.object(w, "request", return_value={"query":{"pages":[{"pageid":2}]}}) as request:
            with self.assertRaises(BotError):
                w.move(page(), "Draft")
            self.assertEqual(request.call_count, 1)
        with patch.object(w, "request", return_value={"query":{"pages":[{"missing":True}]}}) as request:
            with patch.object(w, "latest", return_value=page(revision=11)):
                with self.assertRaises(BotError):
                    w.move(page(), "Draft")
                self.assertEqual(request.call_count, 1)


class DiagnosticTests(unittest.TestCase):
    params = {"action":"query", "meta":"siteinfo"}

    @staticmethod
    def http_error(status, headers=None):
        return urllib.error.HTTPError("https://example.invalid/PRIVATE_QUERY", status,
                                      "PRIVATE_ERROR", headers or {}, io.BytesIO(b"PRIVATE_BODY"))

    @staticmethod
    def response(body, headers=None):
        r = Mock()
        r.headers = headers or {}
        r.read.return_value = body
        ctx = unittest.mock.MagicMock()
        ctx.__enter__.return_value = r
        return ctx

    @patch("bot.time.sleep")
    def test_403_challenge_not_retried(self, sleep):
        w = Wiki()
        w.opener = Mock()
        w.opener.open.side_effect = self.http_error(403, {"cf-mitigated":"challenge"})
        with self.assertRaises(BotError) as result:
            w.request(self.params)
        self.assertEqual(result.exception.diagnostic, "siteinfo:http-403-edge-challenge")
        self.assertEqual(w.opener.open.call_count, 1)
        sleep.assert_not_called()
        self.assertNotIn("PRIVATE", str(result.exception))

    @patch("bot.time.sleep")
    def test_redirect_refused_without_retry(self, sleep):
        w = Wiki()
        w.opener = Mock()
        w.opener.open.side_effect = self.http_error(301, {"Location":"https://elsewhere.invalid"})
        with self.assertRaises(BotError) as result:
            w.request(self.params)
        self.assertEqual(result.exception.diagnostic, "siteinfo:http-301")
        sleep.assert_not_called()

    @patch("bot.time.sleep")
    def test_transient_retry_read_only(self, sleep):
        w = Wiki()
        w.opener = Mock()
        w.opener.open.side_effect = [self.http_error(429, {"Retry-After":"4"}), self.response(b'{"query":{}}')]
        self.assertEqual(w.request(self.params), {"query":{}})
        self.assertEqual(w.opener.open.call_count, 2)
        sleep.assert_called_once_with(4)

    @patch("bot.time.sleep")
    def test_long_retry_after_not_shortened(self, sleep):
        w = Wiki()
        w.opener = Mock()
        w.opener.open.side_effect = self.http_error(429, {"Retry-After":"120"})
        with self.assertRaises(BotError):
            w.request(self.params)
        self.assertEqual(w.opener.open.call_count, 1)
        sleep.assert_not_called()

    @patch("bot.time.sleep")
    def test_post_never_retried_even_when_transient(self, sleep):
        w = Wiki()
        w.opener = Mock()
        w.opener.open.side_effect = self.http_error(503)
        with self.assertRaises(BotError) as result:
            w.request({"action":"edit","token":"PRIVATE_TOKEN"}, post=True)
        self.assertEqual(result.exception.diagnostic, "edit:http-503")
        self.assertEqual(w.opener.open.call_count, 1)
        sleep.assert_not_called()

    @patch("bot.time.sleep")
    def test_non_json_and_unknown_api_error_are_sanitized(self, sleep):
        w = Wiki()
        w.opener = Mock()
        w.opener.open.side_effect = [self.response(b"<html>PRIVATE_BODY</html>"),
                                     self.response(b'{"error":{"code":"PRIVATE_TOKEN","info":"PRIVATE_BODY"}}')]
        for label in ("siteinfo:non-json", "siteinfo:api-other"):
            with self.assertRaises(BotError) as result:
                w.request(self.params)
            self.assertEqual(result.exception.diagnostic, label)
            self.assertNotIn("PRIVATE", str(result.exception))
        sleep.assert_not_called()

    @patch("bot.time.sleep")
    def test_maxlag_retries_bounded(self, sleep):
        w = Wiki()
        w.opener = Mock()
        w.opener.open.side_effect = [self.response(b'{"error":{"code":"maxlag","info":"PRIVATE"}}') for _ in range(3)]
        with self.assertRaises(BotError) as result:
            w.request(self.params)
        self.assertEqual(result.exception.diagnostic, "siteinfo:api-maxlag")
        self.assertEqual(w.opener.open.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    @patch("bot.time.sleep")
    def test_tls_failure_no_retry(self, sleep):
        w = Wiki()
        w.opener = Mock()
        w.opener.open.side_effect = urllib.error.URLError(__import__("ssl").SSLError("PRIVATE"))
        with self.assertRaises(BotError) as result:
            w.request(self.params)
        self.assertEqual(result.exception.diagnostic, "siteinfo:tls")
        sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main()
