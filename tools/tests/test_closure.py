"""Pure closure and retraction, compared with oracles that share no code with them."""
import itertools
import random
import unittest

from town.evidence import close, retract, support_state


def reachable_by_firing(roots, rules):
    """Enumerate every rule-firing sequence; return the set of maximal end states."""
    seen, ends, stack = set(), set(), [frozenset(roots)]
    while stack:
        state = stack.pop()
        if state in seen:
            continue
        seen.add(state)
        steps = [state | {h} for p, h in rules.values() if p <= state and h not in state]
        if steps:
            stack.extend(steps)
        else:
            ends.add(state)
    return ends


def least_height(lit, roots, rules, above=frozenset()):
    """Minimal derivation-tree height by search over trees without a repeated literal on a branch."""
    if lit in roots:
        return 0
    best = None
    for premises, head in rules.values():
        if head != lit or premises & (above | {lit}):
            continue
        heights = [least_height(p, roots, rules, above | {lit}) for p in premises]
        if None not in heights and (best is None or 1 + max(heights) < best):
            best = 1 + max(heights)
    return best


def random_system(rng, size=6):
    lits = [f"l{i}" for i in range(size)]
    rules = {}
    for n in range(rng.randint(0, 2 * size)):
        premises = frozenset(rng.sample(lits, rng.choice([1, 1, 2, 2, 3])))
        rules[f"r{n:02d}"] = (premises, rng.choice(lits))
    return set(rng.sample(lits, rng.randint(0, 3))), rules


def fs(*x):
    return frozenset(x)


class Counterexamples(unittest.TestCase):
    def test_unrooted_cycle_is_empty(self):
        self.assertEqual(close([], {"1": (fs("A"), "B"), "2": (fs("B"), "A")}), {})

    def test_and_premises_need_more_than_reachability(self):
        rules = {"1": (fs("R", "B"), "A"), "2": (fs("A"), "B")}
        self.assertEqual(set(close(["R"], rules)), {"R"})

    def test_self_support_is_dropped_on_retraction(self):
        rules = {"1": (fs("R"), "A"), "2": (fs("A"), "B"), "3": (fs("B"), "A"), "4": (fs("C"), "C")}
        full = close(["R"], rules)
        self.assertEqual(full, {"R": (0, None), "A": (1, "1"), "B": (2, "2")})
        self.assertEqual(retract(full, ["R"], rules, removed_roots=["R"]), {})

    def test_alternative_root_keeps_the_cycle(self):
        rules = {"1": (fs("R"), "A"), "2": (fs("A"), "B"), "3": (fs("B"), "A"), "4": (fs("Q"), "B")}
        roots = ["R", "Q"]
        after = retract(close(roots, rules), roots, rules, removed_roots=["R"])
        self.assertEqual(after, {"Q": (0, None), "B": (1, "4"), "A": (2, "3")})

    def test_rank_is_least_height_and_tie_takes_smallest_rule(self):
        rules = {"z": (fs("R"), "A"), "b": (fs("Q"), "A"), "a": (fs("A"), "B"), "0": (fs("B"), "A")}
        self.assertEqual(close(["R", "Q"], rules)["A"], (1, "b"))

    def test_empty_premises_are_refused(self):
        with self.assertRaises(ValueError):
            close([], {"1": (fs(), "A")})

    def test_states(self):
        self.assertEqual(support_state({}, "i"), "unresolved")
        self.assertEqual(support_state({"i/positive": 0}, "i"), "supported_under_recorded_evidence")
        self.assertEqual(support_state({"i/negative": 0}, "i"), "contrary_evidence_supported")
        self.assertEqual(support_state({"i/positive": 0, "i/negative": 0}, "i"), "disputed")


class RandomSystems(unittest.TestCase):
    def test_closure_against_firing_sequences_and_derivation_trees(self):
        rng = random.Random(1)
        for _ in range(1500):
            roots, rules = random_system(rng)
            got = close(roots, rules)
            self.assertEqual(reachable_by_firing(roots, rules), {frozenset(got)})
            for lit, (rank, rid) in got.items():
                self.assertEqual(rank, least_height(lit, roots, rules))
                if lit in roots:
                    self.assertIsNone(rid)
                    continue
                best = [r for r, (p, h) in rules.items()
                        if h == lit and p <= set(got) and 1 + max(got[q][0] for q in p) == rank]
                self.assertEqual(rid, min(best))

    def test_result_is_the_intersection_of_all_closed_supersets(self):
        rng = random.Random(2)
        lits = [f"l{i}" for i in range(6)]
        subsets = [set(c) for k in range(7) for c in itertools.combinations(lits, k)]
        for _ in range(500):
            roots, rules = random_system(rng)
            closed = [s for s in subsets if roots <= s and all(h in s for p, h in rules.values() if p <= s)]
            self.assertEqual(set(close(roots, rules)), set.intersection(*closed))

    def test_permutations_give_the_same_certificate(self):
        rng = random.Random(3)
        for _ in range(500):
            roots, rules = random_system(rng)
            items, order = list(rules.items()), list(roots)
            expected = close(order, rules)
            rng.shuffle(items)
            rng.shuffle(order)
            self.assertEqual(close(order, dict(items)), expected)

    def test_incremental_retraction_equals_recomputation(self):
        rng = random.Random(4)
        for case in range(4000):
            roots, rules = random_system(rng, size=rng.randint(3, 9))
            closure = close(roots, rules)
            for _ in range(3):  # successive retractions reuse the incremental result
                gone_roots = {b for b in roots if rng.random() < 0.4}
                gone_rules = {r for r in rules if rng.random() < 0.25}
                closure = retract(closure, roots, rules, gone_roots, gone_rules)
                roots -= gone_roots
                rules = {k: v for k, v in rules.items() if k not in gone_rules}
                self.assertEqual(closure, close(roots, rules), f"case {case}")


if __name__ == "__main__":
    unittest.main()
