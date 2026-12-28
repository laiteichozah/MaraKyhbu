"""Offline fixtures: synthetic text tests the guards, not factual claims in Mara."""
from copy import deepcopy
from datetime import date, timedelta
import unittest

from selector import Candidate, PublicWiki, ReadError, assess, choose, run

# Synthetic lexical smoke fixture only. Never publish this as an article.
paragraph = ("Mara reih nata zy zydua liata mawh sy eima chô ngiahpa ta vaw. "
             "Byhnâ piepasaituhpa patlôsa zy liata chô nata eima teh suh. ")*6
good = paragraph + "\n\n" + paragraph + "\n\n== Source ==\n<ref>Documentation fixture only</ref>"

def row(pageid=11, title="Fixture only", text=good, revision=101, stable=101):
    return {"pageid":pageid,"ns":0,"title":title,"contentmodel":"wikitext","pagelanguage":"mrh",
            "lastrevid":revision,"flagged":{"stable_revid":stable},
            "revisions":[{"revid":revision,"slots":{"main":{"contentmodel":"wikitext","content":text}}}],
            "categories":[],"pageprops":{}}

class SelectorTests(unittest.TestCase):
    def test_candidate_positive(self):
        candidate, reason = assess(row(), "Hmia pi")
        self.assertEqual(reason, "eligible")
        self.assertEqual(candidate.revision, 101)

    def test_invalid_not_approved(self):
        for change in ({"flagged":{}},{"flagged":{"stable_revid":100}},
                       {"flagged":{"stable_revid":101,"pending_since":"2026-01-01"}},
                       {"lastrevid":102}, {"flagged":None}):
            r = row()
            r.update(change)
            self.assertEqual(assess(r,"Hmia pi")[1],"not-current-reviewed")

    def test_exclusions(self):
        for change in ({"title":"Hmia pi"},{"title":"Hmia tôhpipa"},{"title":"custom home"},
                       {"title":"Draft:Test"},{"title":"Test article"},{"ns":2},
                       {"redirect":True},{"missing":True},{"invalid":True},
                       {"title":"bad|markup"}):
            r = row()
            r.update(change)
            self.assertIsNone(assess(r,"custom home")[0])

    def test_maintenance(self):
        for change in ({"categories":[{"title":"Category:Stub"}]},
                       {"pageprops":{"disambiguation":""}}):
            r = row()
            r.update(change)
            self.assertIsNone(assess(r,"Hmia pi")[0])
        for addition in ("{{Stub}}","{{Translation requested}}","<!-- MaraLanguageBot -->"):
            self.assertIsNone(assess(row(text=good+addition),"Hmia pi")[0])

    def test_short_and_no_reference(self):
        self.assertEqual(assess(row(text="Mara reih."),"Hmia pi")[1],"short")
        self.assertEqual(assess(row(text=good.split("<ref>")[0]),"Hmia pi")[1],"insufficient-structure")

    def test_foreign_and_ambiguous(self):
        english = ("The article is about history and the people of this area. "*80)
        for text in (english, english + good, "မြန်မာစာကို ရေးသားသည်။ "*100+good,
                     "{{unbalanced template" + good):
            self.assertIsNone(assess(row(text=text),"Hmia pi")[0])

    def test_missing_revision_or_model(self):
        r = row()
        r["revisions"]=[]
        self.assertIsNone(assess(r,"Hmia pi")[0])
        r = row()
        r["revisions"][0]["slots"]["main"]["contentmodel"]="json"
        self.assertIsNone(assess(r,"Hmia pi")[0])

    def test_rotation_and_popularity_quality_precedence(self):
        a=Candidate(1,"A",11,300,2,2,2)
        b=Candidate(2,"B",12,310,2,2,2)
        c=Candidate(3,"C",13,200,1,1,1)
        day=date(2026,12,28)
        self.assertNotEqual(choose([a,b,c],day)[0],choose([a,b,c],day+timedelta(days=1))[0])
        self.assertEqual(choose([a,b,c],day,{1:10,2:20,3:999999})[0],b)
        self.assertEqual(choose([a,b,c],day,{1:10,2:20,3:999999},recent=[2])[0],a)
        self.assertEqual(choose([a,b,c],day,{1:10,2:20})[1],"quality-then-daily-rotation")
        self.assertEqual(choose([],day),(None,"none"))

class FakeWiki:
    def __init__(self,changed=False,include=True):
        self.changed=changed; self.include=include
    def site(self):
        return {"general":{"mainpage":"Hmia pi"},"extensions":[{"name":"FlaggedRevs"}]}
    def pages(self,cap):
        yield row(title="Hmia pi")
        if self.include:
            yield row(12,"Synthetic fixture")
    def latest(self,pid):
        return row(12,"Synthetic fixture",revision=102 if self.changed else 101)
    def pageviews(self,*args):
        raise AssertionError("No pageviews without verified provider")

class WorkflowTests(unittest.TestCase):
    def test_run_safe(self):
        result=run(FakeWiki(),date(2026,12,28))
        self.assertEqual(result["scanned"],2)
        self.assertEqual(result["eligible"],1)
        self.assertEqual(result["selected"]["reviewed_revision"],101)
        self.assertEqual(result["write_actions"],0)
        self.assertFalse(result["local_pageview_backend_verified"])

    def test_recheck(self):
        with self.assertRaises(ReadError):
            run(FakeWiki(changed=True))
        self.assertIsNone(run(FakeWiki(include=False))["selected"])

    def test_readonly_batch_no_rvlimit(self):
        class FakeAPI(PublicWiki):
            def __init__(self): self.seen=[]
            def query(self,**params):
                self.seen.append(params)
                if params.get("list")=="allpages":
                    return {"query":{"allpages":[{"pageid":11,"ns":0},{"pageid":12,"ns":0}]}}
                return {"query":{"pages":[row(),row(12)]}}
        api=FakeAPI()
        self.assertEqual(len(list(api.pages(5))),2)
        self.assertEqual(api.seen[0]["apnamespace"],0)
        self.assertEqual(api.seen[0]["apfilterredir"],"nonredirects")
        self.assertNotIn("rvlimit",api.seen[1])
        self.assertEqual(api.seen[1]["pageids"],"11|12")
        with self.assertRaises(ReadError):
            list(api.pages(1))

    def test_categories_continuation_and_change(self):
        class FakeAPI(PublicWiki):
            def __init__(self,changed=False): self.changed=changed
            def query(self,**params):
                if params.get("list")=="allpages":
                    return {"query":{"allpages":[{"pageid":11,"ns":0}]}}
                if "clcontinue" not in params:
                    return {"query":{"pages":[row()]},"continue":{"clcontinue":"11|a","continue":"||"}}
                r=row(revision=102 if self.changed else 101,stable=102 if self.changed else 101)
                r["categories"]=[{"title":"Category:Stub"}]
                return {"query":{"pages":[r]}}
        self.assertEqual(assess(list(FakeAPI().pages())[0],"Hmia pi")[1],"maintenance")
        with self.assertRaises(ReadError):
            list(FakeAPI(True).pages())

if __name__ == "__main__":
    unittest.main()
