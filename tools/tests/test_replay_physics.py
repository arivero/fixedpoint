"""Cross-repository acceptance checks, using only committed local metadata."""
from copy import deepcopy
import unittest

from replay_physics import read, replay


class PhysicsReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = read()
        cls.base = replay(cls.fixture)
        cls.initial = cls.base[1]["support"]

    def setUp(self):
        self.data = deepcopy(self.fixture)

    def lost(self, *withdrawn):
        _, cert = replay(self.data, withdrawn, self.base)
        return self.initial.keys() - cert["support"].keys(), cert

    def test_baseline(self):
        cat, cert = self.base
        self.assertEqual(cat.problems, [])
        self.assertEqual(len(cat.roots), 12)
        self.assertEqual(len(cat.rules), 8)
        self.assertEqual(cert["states"]["protected"], "contrary_evidence_supported")
        self.assertEqual({k for k, s in cert["states"].items() if s == "unresolved"},
                         {"allodd", "residual", "symmetry"})
        self.assertEqual(self.initial["ratio/positive"]["rank"], 2)
        self.assertEqual(self.initial["c11/positive"]["rule"], "c11#by-fock")

    def test_withdraw_assumption(self):
        lost, cert = self.lost("square")
        self.assertEqual(lost, {"square/positive", "masses/positive", "ratio/positive"})
        self.assertEqual(cert["states"]["ratio"], "unresolved")
        self.assertIn("norm/positive", cert["support"])

    def test_withdraw_calculation_then_both(self):
        lost, cert = self.lost("f11")
        self.assertEqual(lost, {"f11/positive", "agreement/positive"})
        self.assertEqual(cert["support"]["c11/positive"]["rule"], "c11#by-local")
        self.assertIn("through11/positive", cert["support"])
        both, _ = self.lost("f11", "local11")
        self.assertEqual(both - lost, {"local11/positive", "c11/positive", "through11/positive"})

    def test_revision_changed_even_with_same_file_digest(self):
        sources = self.data["sources"]
        sources["inverse"]["revision"] = sources["nonet"]["revision"]
        cat, cert = replay(self.data, before=self.base)
        self.assertEqual({(p["idea"], p["reason"]) for p in cat.problems},
                         {("norm", "stale_file"), ("masses", "stale_file")})
        self.assertEqual(self.initial.keys() - cert["support"].keys(),
                         {"norm/positive", "masses/positive", "ratio/positive"})

    def test_no_automatic_renewal(self):
        self.data["rules"]["substitute"]["premises"].remove("square")
        self.data["rules"]["by-fock"]["argument"] = "Read the ticket."
        self.data["hypotheses"]["shape"] = "Any stationary point."
        cat, cert = replay(self.data, before=self.base)
        self.assertIn("stale_file", {p["reason"] for p in cat.problems})
        self.assertEqual(cert["states"]["masses"], "unresolved")
        self.assertEqual(cert["states"]["stationary"], "unresolved")
        self.assertEqual(cert["support"]["c11/positive"]["rule"], "c11#by-local")

    def test_isolated_admission(self):
        cat, cert = replay(self.data, fixture_policy=False)
        self.assertFalse(cert["support"])
        self.assertEqual({p["reason"] for p in cat.problems}, {"not_admitted"})
        for kind in ("citation", "question", "closed-ticket"):
            self.data["claims"]["norm"]["type"] = kind
            self.assertNotIn("norm/positive", replay(self.data)[0].roots)
        self.data["claims"]["f11"]["review"] = "pending"
        self.assertNotIn("f11/positive", replay(self.data)[0].roots)

    def test_changed_summand(self):
        self.data["claims"]["f11"]["evidence"][0] = "1/2"
        with self.assertRaisesRegex(ValueError, "arithmetic mismatch"):
            replay(self.data)
