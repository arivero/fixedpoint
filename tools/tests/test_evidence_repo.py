"""The acceptance fixtures on temporary repositories, plus the independent checker."""
import copy
import random
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from town.blog_draft import draft_post
from town.evaluator import evaluate_post
from town.evidence import build_certificate, file_hash, load_catalog, read_certificate, text_hash
from town.evidence_check import check
from town.frontmatter import load_markdown, save_markdown
from town.indexer import run as run_indexer, scan_ideas
from town.linting import lint, lint_warnings

DOC = "doc_20260101_00000001"


class Repo:
    def __init__(self, case):
        self.root = Path(tempfile.mkdtemp())
        case.addCleanup(shutil.rmtree, self.root)
        self.write("ideas/evidence-policies.yml", "policies:\n  review: test policy\n")
        doc = f"vault/owned/{DOC}"
        save_markdown(self.path(f"{doc}/doc.md"), {
            "id": DOC, "title": "d", "created": "2026-01-01", "updated": "2026-01-01",
            "license": {"status": "owned"}}, "notes\n")
        self.write(f"{doc}/transcript.md", "source text\n")
        self.write("lab/argument.md", "argument text\n")

    def path(self, rel):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def write(self, rel, text):
        self.path(rel).write_text(text, encoding="utf-8")

    @staticmethod
    def statement(name):
        return f"Claim {name} holds."

    def hash_of(self, name):
        return text_hash(self.statement(name))

    def idea(self, name, **extra):
        meta = {"id": name, "title": name, "created": "2026-01-01", "updated": "2026-01-01",
                "status": "seed", "sources": [{"doc": DOC, "locator": "s1"}], **extra}
        body = f"Atomic idea statement:\n\n{self.statement(name)}\n\nNotes:\nfree text\n"
        save_markdown(self.path(f"ideas/{name}.md"), meta, body)

    def att(self, name, polarity="positive"):
        rel = f"vault/owned/{DOC}/transcript.md"
        return {"polarity": polarity, "claim_hash": self.hash_of(name), "policy": "review",
                "source": {"doc": DOC, "locator": "s1", "path": rel, "sha256": file_hash(self.root / rel)}}

    def rule(self, rid, head, *premises, polarity="positive"):
        return {"id": rid, "polarity": polarity, "claim_hash": self.hash_of(head), "policy": "review",
                "premises": [{"idea": p, "polarity": "positive", "claim_hash": self.hash_of(p)} for p in premises],
                "argument": {"path": "lab/argument.md", "sha256": file_hash(self.root / "lab/argument.md")}}

    def certificate(self):
        cert = build_certificate(load_catalog(self.root))
        errors = check(self.root, cert)
        assert not errors, errors
        return cert

    def supported(self):
        return {lit.split("/")[0] for lit in self.certificate()["support"]}

    def reasons(self):
        return {(p["idea"], p["reason"]) for p in load_catalog(self.root).problems}

    def rooted_cycle(self, with_q=False):
        """R -> A -> B -> A, optionally Q -> B."""
        self.idea("R", evidence=[self.att("R")])
        self.idea("A", derivations=[self.rule("from-r", "A", "R"), self.rule("from-b", "A", "B")])
        derivations = [self.rule("from-a", "B", "A")]
        if with_q:
            self.idea("Q", evidence=[self.att("Q")])
            derivations.append(self.rule("from-q", "B", "Q"))
        self.idea("B", derivations=derivations)


class Fixtures(unittest.TestCase):
    def setUp(self):
        self.repo = Repo(self)

    def test_1_unrooted_cycle(self):
        r = self.repo
        r.idea("A", derivations=[r.rule("x", "A", "B")], status="validated")
        r.idea("B", derivations=[r.rule("x", "B", "A")], status="published")
        self.assertEqual(r.supported(), set())
        self.assertEqual(r.certificate()["states"], {"A": "unresolved", "B": "unresolved"})

    def test_2_rooted_and_cycle(self):
        r = self.repo
        r.idea("R", evidence=[r.att("R")])
        r.idea("A", derivations=[r.rule("x", "A", "R", "B")])
        r.idea("B", derivations=[r.rule("x", "B", "A")])
        self.assertEqual(r.supported(), {"R"})

    def test_3_entry_rule(self):
        r = self.repo
        r.rooted_cycle()
        r.idea("C", derivations=[r.rule("x", "C", "A", "B")])
        r.idea("D", derivations=[r.rule("x", "D", "C", "Z")])
        r.idea("Z")
        self.assertEqual(r.supported(), {"R", "A", "B", "C"})
        self.assertEqual(r.certificate()["support"]["C/positive"]["rank"], 3)

    def test_4_root_withdrawal(self):
        r = self.repo
        r.rooted_cycle()
        self.assertEqual(run_indexer(r.root)[:1], ["gained support: A/positive"])
        r.idea("R", evidence=[{**r.att("R"), "withdrawn": True}])
        self.assertEqual(r.supported(), set())
        self.assertEqual(run_indexer(r.root), [f"lost support: {x}/positive" for x in "ABR"])
        self.assertEqual(check(r.root, read_certificate(r.root)), [])

    def test_derivation_withdrawal(self):
        r = self.repo
        r.rooted_cycle()
        r.idea("A", derivations=[{**r.rule("from-r", "A", "R"), "withdrawn": True}, r.rule("from-b", "A", "B")])
        self.assertEqual(r.supported(), {"R"})

    def test_5_alternative_root(self):
        r = self.repo
        r.rooted_cycle(with_q=True)
        r.idea("R")
        self.assertEqual(r.supported(), {"Q", "A", "B"})

    def test_6_disputed_without_explosion(self):
        r = self.repo
        r.idea("A", evidence=[r.att("A"), r.att("A", "negative")])
        r.idea("C")
        cert = r.certificate()
        self.assertEqual(cert["states"], {"A": "disputed", "C": "unresolved"})
        self.assertEqual(set(cert["support"]), {"A/positive", "A/negative"})

    def test_7_changed_source_claim_and_argument(self):
        r = self.repo
        r.rooted_cycle()
        transcript = f"vault/owned/{DOC}/transcript.md"
        r.write(transcript, "edited source\n")
        self.assertEqual(r.supported(), set())
        self.assertIn(("R", "stale_file"), r.reasons())
        r.idea("R", evidence=[r.att("R")])  # renewed
        self.assertEqual(r.supported(), {"R", "A", "B"})

        r.write("lab/argument.md", "edited argument\n")
        self.assertEqual(r.supported(), {"R"})

        r.write("lab/argument.md", "argument text\n")
        card = r.root / "ideas" / "A.md"
        card.write_text(card.read_text().replace("free text", "other notes"))
        self.assertEqual(r.supported(), {"R", "A", "B"})  # notes are outside the claim
        card.write_text(card.read_text().replace("Claim A holds.", "Claim A holds sometimes."))
        self.assertEqual(r.supported(), {"R"})
        self.assertIn(("A", "stale_claim"), r.reasons())  # head binding
        self.assertIn(("B", "stale_claim"), r.reasons())  # premise binding
        self.assertEqual(lint(r.root), [])
        self.assertTrue(lint_warnings(r.root))

    def test_8_discovery_order(self):
        r = self.repo
        r.rooted_cycle(with_q=True)
        expected = build_certificate(load_catalog(r.root))
        real = Path.glob
        rng = random.Random(0)

        def shuffled(self, pattern, **kw):
            found = list(real(self, pattern, **kw))
            rng.shuffle(found)
            return found

        for _ in range(20):
            with mock.patch.object(Path, "glob", shuffled):
                self.assertEqual(build_certificate(load_catalog(r.root)), expected)

    def test_9_forged_certificates_are_rejected(self):
        r = self.repo
        r.rooted_cycle()
        r.idea("C", derivations=[r.rule("x", "C", "A", "B")])
        good = r.certificate()

        def rejected(edit):
            cert = copy.deepcopy(good)
            edit(cert["support"], cert)
            self.assertNotEqual(check(r.root, cert), [])

        rejected(lambda s, c: s["B/positive"].update(rank=1))        # no strict descent
        rejected(lambda s, c: s["A/positive"].update(rank=0))
        rejected(lambda s, c: s["C/positive"].update(premises=["A/positive"]))
        rejected(lambda s, c: s.pop("A/positive"))                    # premise absent
        rejected(lambda s, c: s.pop("C/positive"))                    # incomplete
        rejected(lambda s, c: s.pop("R/positive"))                    # root omitted
        rejected(lambda s, c: s["R/positive"].update(rank=1))
        rejected(lambda s, c: s["A/positive"].update(rule="A#from-b", premises=["B/positive"]))
        rejected(lambda s, c: s["A/positive"].update(rule="C#x"))
        rejected(lambda s, c: s["A/positive"].update(rule="nope"))
        rejected(lambda s, c: s["A/positive"].update(rule=["A#from-r"]))
        rejected(lambda s, c: s.update({7: dict(s["A/positive"])}))
        rejected(lambda s, c: s["C/positive"].update(claim_hash="sha256:0"))
        rejected(lambda s, c: s.update({"A/negative": dict(s["A/positive"])}))
        rejected(lambda s, c: c["states"].update(C="unresolved"))
        rejected(lambda s, c: c["states"].pop("C"))

        # Incomplete certificates whose state table is consistent with their support.
        def hide(*names):
            def edit(support, cert):
                for name in names:
                    del support[f"{name}/positive"]
                    cert["states"][name] = "unresolved"
            return edit

        rejected(hide("C"))                    # only rule closure catches this
        rejected(hide("R", "A", "B", "C"))     # only root inclusion catches this

        # A self-supporting cycle presented as support after the root is gone.
        r.idea("R")
        forged = copy.deepcopy(good)
        del forged["support"]["R/positive"]
        forged["support"]["A/positive"].update(rule="A#from-b", premises=["B/positive"], rank=3)
        forged["states"]["R"] = "unresolved"
        self.assertNotEqual(check(r.root, forged), [])


class Admission(unittest.TestCase):
    def setUp(self):
        self.repo = Repo(self)

    def test_inadmissible_entries(self):
        r = self.repo
        outside = f"vault/private/{DOC}.md"
        r.write(outside, "private\n")
        cases = {
            "unlisted_policy": {**r.att("A"), "policy": "llm-extraction"},
            "no_policy": {k: v for k, v in r.att("A").items() if k != "policy"},
            "other_folder": {**r.att("A"), "source": {
                "doc": DOC, "locator": "s", "path": "lab/argument.md", "sha256": file_hash(r.root / "lab/argument.md")}},
            "private": {"claim_hash": r.hash_of("A"), "policy": "review",
                        "certificate": {"path": outside, "sha256": file_hash(r.root / outside)}},
            "no_locator": {**r.att("A"), "source": {**r.att("A")["source"], "locator": ""}},
            "bare": {"policy": "review", "claim_hash": r.hash_of("A")},
        }
        for label, att in cases.items():
            r.idea("A", evidence=[att], status="validated")
            self.assertEqual(r.supported(), set(), label)

    def test_checked_certificate_root(self):
        r = self.repo
        rel = "lab/argument.md"
        r.idea("A", evidence=[{"claim_hash": r.hash_of("A"), "policy": "review",
                               "certificate": {"path": rel, "sha256": file_hash(r.root / rel)}}])
        self.assertEqual(r.supported(), {"A"})

    def test_lint_errors_for_broken_entries(self):
        r = self.repo
        r.idea("A", derivations=[r.rule("x", "A")])
        r.idea("B", derivations=[{**r.rule("x", "B", "A"), "premises": [{"idea": "gone"}]}])
        r.idea("C", derivations=[r.rule("x", "C", "A"), r.rule("x", "C", "B")])
        self.assertEqual(r.supported(), set())
        self.assertEqual(r.reasons(), {("A", "malformed"), ("B", "unknown_premise"), ("C", "duplicate_rule_id")})
        self.assertEqual(len(lint(r.root)), 4)

    def test_duplicate_idea_id_is_excluded(self):
        r = self.repo
        r.idea("A", evidence=[r.att("A")])
        shutil.copy(r.root / "ideas/A.md", r.root / "ideas/A-copy.md")
        self.assertEqual(r.supported(), set())

    def test_unreadable_inputs_are_findings(self):
        r = self.repo
        att = r.att("A")
        att.pop("source")
        att["certificate"] = {"path": "a\0b", "sha256": "x"}
        r.idea("A", evidence=[att])
        self.assertEqual(r.reasons(), {("A", "malformed")})
        self.assertEqual(r.supported(), set())
        for text in ("- review\n", "policies: 5\n", "policies: [\n"):
            r.write("ideas/evidence-policies.yml", text)
            self.assertIn(("*", "malformed_policy_file"), r.reasons())
            self.assertEqual(r.supported(), set())

    def test_index_rewrites_an_unreadable_certificate(self):
        r = self.repo
        r.idea("A", evidence=[r.att("A")])
        r.path("catalog/evidence.yml")  # creates catalog/
        for text in ("<<<<<<< HEAD\nversion: 1\n=======\n", "- 1\n"):
            r.write("catalog/evidence.yml", text)
            self.assertTrue(check(r.root, read_certificate(r.root)))
            run_indexer(r.root)
            self.assertEqual(check(r.root, read_certificate(r.root)), [])


class Integration(unittest.TestCase):
    def test_index_scan_and_post_report_support(self):
        r = Repo(self)
        r.rooted_cycle()
        self.assertIn("evidence", [i for i in scan_ideas(r.root) if i["id"] == "R"][0])
        run_indexer(r.root)
        self.assertIn("supported_under_recorded_evidence", (r.root / "catalog/ideas.md").read_text())
        self.assertIn("A#from-r", (r.root / "catalog/evidence.md").read_text())
        ids = ["idea_20260101_0000000a", "idea_20260101_0000000b"]
        r.idea(ids[0], evidence=[{**r.att(ids[0]), "claim_hash": "sha256:old"}], status="published")
        r.idea(ids[1], evidence=[r.att(ids[1])])
        save_markdown(r.path("docs/_posts/p.md"), {"idea_ids": ids}, " ".join(ids) + " Further reading\n")
        ok, findings = evaluate_post(r.root, "docs/_posts/p.md")
        self.assertTrue(ok)
        self.assertIn(f"{ids[0]}: lifecycle status=published, support=unresolved (inactive: evidence 0: stale_claim)", findings)
        self.assertIn(f"{ids[1]}: lifecycle status=seed, support=supported_under_recorded_evidence", findings)


class Writer(unittest.TestCase):
    def test_draft_prompt_carries_the_support_state(self):
        r = Repo(self)
        iid = "idea_20260101_0000000a"
        r.idea(iid)
        with mock.patch("town.blog_draft.LLMClient.from_env") as from_env:
            from_env.return_value.complete.return_value = "body"
            draft_post(r.root, issue_title="t", issue_body=iid)
        self.assertIn("SUPPORT: unresolved", from_env.return_value.complete.call_args.kwargs["user"])


class CheckerAgreement(unittest.TestCase):
    def test_random_catalogs(self):
        """The checker re-reads the cards itself and must accept what the builder emits."""
        rng = random.Random(5)
        for _ in range(60):
            r = Repo(self)
            names = "ABCDE"
            for name in names:
                evidence, derivations = [], []
                if rng.random() < 0.3:
                    evidence.append(r.att(name, rng.choice(["positive", "positive", "negative"])))
                for n in range(rng.randint(0, 3)):
                    premises = rng.sample(names, rng.choice([1, 2]))
                    derivations.append(r.rule(f"r{n}", name, *premises))
                for item in evidence + derivations:
                    x = rng.random()
                    if x < 0.08:
                        item["withdrawn"] = True
                    elif x < 0.16:
                        item["claim_hash"] = "sha256:old"
                    elif x < 0.24:
                        item["policy"] = "nobody"
                r.idea(name, evidence=evidence, derivations=derivations)
            r.certificate()


if __name__ == "__main__":
    unittest.main()
