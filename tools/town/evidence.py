"""Grounded evidence closure over idea cards (see docs/evidence.md).

A literal is "<idea_id>/positive" or "<idea_id>/negative". Attested roots and
admitted Horn rules are read from idea frontmatter; support is the least set
containing the active roots and closed under the active rules.

A closure is a dict {literal: (rank, rule_id or None)}. The rank is the least
derivation-tree height; the recorded rule is the smallest rule id attaining it,
so the certificate depends only on the roots and rules.
"""
from __future__ import annotations

import hashlib
import heapq
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping

import yaml

from .frontmatter import load_markdown

POLARITIES = ("positive", "negative")
POLICY_FILE = Path("ideas") / "evidence-policies.yml"
CERTIFICATE_FILE = Path("catalog") / "evidence.yml"
STATEMENT_HEADING = "Atomic idea statement:"
END_HEADINGS = {"Notes:", "Rationale / derivation:", "Implications / tests:", "Links:"}
# Reasons that mean the card itself is wrong (lint errors); the others are states of the evidence.
STRUCTURAL_REASONS = {"malformed", "duplicate_rule_id", "unknown_premise", "duplicate_idea_id", "malformed_policy_file"}

STATES = {
    (False, False): "unresolved",
    (True, False): "supported_under_recorded_evidence",
    (False, True): "contrary_evidence_supported",
    (True, True): "disputed",
}

Rules = Mapping[str, tuple[frozenset[str], str]]  # rule id -> (premises, head)
Closure = dict[str, tuple[int, "str | None"]]


# ---------------------------------------------------------------- pure core

def _watchers(rules: Rules) -> dict[str, list[str]]:
    watch: dict[str, list[str]] = {}
    for rid in sorted(rules):
        premises = rules[rid][0]
        if not premises:
            raise ValueError(f"rule {rid} has no premises; use an attested root")
        for p in premises:
            watch.setdefault(p, []).append(rid)
    return watch


def close(roots: Iterable[str], rules: Rules) -> Closure:
    """Least fixed point by counter-based propagation, linear after sorting."""
    watch = _watchers(rules)
    result: Closure = {b: (0, None) for b in sorted(set(roots))}
    queue = deque(result)
    remaining = {rid: len(premises) for rid, (premises, _) in rules.items()}
    while queue:
        for rid in watch.get(queue.popleft(), []):
            remaining[rid] -= 1
            if remaining[rid]:
                continue
            premises, head = rules[rid]
            rank = 1 + max(result[p][0] for p in premises)
            if head not in result:
                result[head] = (rank, rid)
                queue.append(head)
            elif result[head][0] == rank and rid < result[head][1]:
                result[head] = (rank, rid)
    return result


def retract(
    closure: Closure,
    roots: Iterable[str],
    rules: Rules,
    removed_roots: Iterable[str] = (),
    removed_rules: Iterable[str] = (),
) -> Closure:
    """Incremental retraction: overdelete, then rederive (DRed).

    `closure` must equal close(roots, rules). The result equals
    close(roots - removed_roots, rules - removed_rules).
    """
    removed_roots, removed_rules = set(removed_roots), set(removed_rules)
    kept_roots = set(roots) - removed_roots
    kept_rules = {rid: r for rid, r in rules.items() if rid not in removed_rules}
    watch = _watchers(rules)

    # Overdelete every consequence that any derivation links to a removed item.
    stack = [b for b in set(roots) & removed_roots]
    stack += [rules[rid][1] for rid in removed_rules if rid in rules]
    deleted: set[str] = set()
    while stack:
        lit = stack.pop()
        if lit in deleted or lit in kept_roots or lit not in closure:
            continue
        deleted.add(lit)
        stack.extend(rules[rid][1] for rid in watch.get(lit, []))

    # Rederive in rank order, starting from the untouched literals.
    result: Closure = {lit: v for lit, v in closure.items() if lit not in deleted}
    remaining: dict[str, int] = {}
    heap: list[tuple[int, str]] = []

    def push(rid: str) -> None:
        premises = kept_rules[rid][0]
        heapq.heappush(heap, (1 + max(result[p][0] for p in premises), rid))

    for rid, (premises, head) in kept_rules.items():
        if head in deleted:
            remaining[rid] = sum(1 for p in premises if p not in result)
            if not remaining[rid]:
                push(rid)
    while heap:
        rank, rid = heapq.heappop(heap)
        head = kept_rules[rid][1]
        if head in result:
            continue
        result[head] = (rank, rid)
        for other in watch.get(head, []):
            if other in remaining:
                remaining[other] -= 1
                if not remaining[other]:
                    push(other)
    return result


def support_state(closure: Mapping[str, Any], idea_id: str) -> str:
    return STATES[(f"{idea_id}/positive" in closure, f"{idea_id}/negative" in closure)]


# ---------------------------------------------------------------- repository

def statement_of(body: str) -> str:
    """The claim text: what follows the statement heading, up to the next card heading."""
    out: list[str] = []
    inside = False
    for line in body.split("\n"):
        if not inside:
            if line.startswith(STATEMENT_HEADING):
                inside = True
                out.append(line[len(STATEMENT_HEADING):].strip())
        elif line.strip() in END_HEADINGS:
            break
        else:
            out.append(line.rstrip())
    return "\n".join(out).strip()


def text_hash(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def file_hash(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def load_policies(repo_root: Path) -> set[str] | None:
    """Admitted policy names; None if the policy file cannot be understood."""
    path = repo_root / POLICY_FILE
    if not path.exists():
        return set()
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        return None
    names = (data.get("policies") or {}) if isinstance(data, dict) else None
    return {str(k) for k in names} if isinstance(names, (dict, list)) else None


@dataclass
class Catalog:
    policies: set[str] = field(default_factory=set)
    claims: dict[str, str] = field(default_factory=dict)  # idea id -> claim hash ("" if no statement)
    lifecycle: dict[str, str] = field(default_factory=dict)
    roots: set[str] = field(default_factory=set)
    rules: dict[str, tuple[frozenset[str], str]] = field(default_factory=dict)
    problems: list[dict[str, str]] = field(default_factory=list)

    def problem(self, idea: str, kind: str, ref: Any, reason: str) -> None:
        self.problems.append({"idea": idea, "kind": kind, "ref": str(ref), "reason": reason})


def _artifact_problem(repo_root: Path, rel: Any, digest: Any, under: list[str] | None = None) -> str | None:
    if not isinstance(rel, str) or not isinstance(digest, str):
        return "malformed"
    root = repo_root.resolve()
    try:
        path = (root / rel).resolve()
    except (OSError, ValueError):  # e.g. an embedded null character
        return "malformed"
    if not path.is_relative_to(root):
        return "malformed"
    parts = path.relative_to(root).parts
    if "private" in parts:
        return "malformed"
    if under is not None and not any(path.is_relative_to(root / u) for u in under):
        return "malformed"
    if not path.is_file():
        return "missing_file"
    return None if file_hash(path) == digest else "stale_file"


def _root_problem(repo_root: Path, cat: Catalog, idea: str, att: Any) -> str | None:
    if not isinstance(att, dict) or att.get("polarity", "positive") not in POLARITIES:
        return "malformed"
    if att.get("withdrawn"):
        return "withdrawn"
    if str(att.get("policy", "")) not in cat.policies:
        return "not_admitted"
    if not cat.claims[idea]:
        return "empty_statement"
    if att.get("claim_hash") != cat.claims[idea]:
        return "stale_claim"
    source, cert = att.get("source"), att.get("certificate")
    if isinstance(source, dict) and cert is None:
        doc, locator = source.get("doc"), source.get("locator")
        if not (isinstance(doc, str) and doc and "/" not in doc and doc not in {".", ".."} and locator):
            return "malformed"
        under = [f"vault/{kind}/{doc}" for kind in ("owned", "references", "raw")]
        if not any((repo_root / "vault" / kind / doc / "doc.md").is_file() for kind in ("owned", "references")):
            return "missing_file"
        return _artifact_problem(repo_root, source.get("path"), source.get("sha256"), under)
    if isinstance(cert, dict) and source is None:
        return _artifact_problem(repo_root, cert.get("path"), cert.get("sha256"))
    return "malformed"


def _premises(rule: Any) -> list[dict[str, Any]] | None:
    prem = rule.get("premises")
    if not isinstance(prem, list) or not prem:
        return None
    for q in prem:
        if not (isinstance(q, dict) and isinstance(q.get("idea"), str) and q.get("polarity", "positive") in POLARITIES):
            return None
    return prem


def _rule_problem(repo_root: Path, cat: Catalog, idea: str, rule: dict[str, Any]) -> str | None:
    prem = _premises(rule)
    if prem is None or rule.get("polarity", "positive") not in POLARITIES:
        return "malformed"
    if any(q["idea"] not in cat.claims for q in prem):
        return "unknown_premise"
    if rule.get("withdrawn"):
        return "withdrawn"
    if str(rule.get("policy", "")) not in cat.policies:
        return "not_admitted"
    if not cat.claims[idea] or any(not cat.claims[q["idea"]] for q in prem):
        return "empty_statement"
    if rule.get("claim_hash") != cat.claims[idea] or any(q.get("claim_hash") != cat.claims[q["idea"]] for q in prem):
        return "stale_claim"
    argument = rule.get("argument")
    if not isinstance(argument, dict):
        return "malformed"
    return _artifact_problem(repo_root, argument.get("path"), argument.get("sha256"))


def load_catalog(repo_root: Path) -> Catalog:
    policies = load_policies(repo_root)
    cat = Catalog(policies=policies or set())
    if policies is None:
        cat.problem("*", "policy", POLICY_FILE.as_posix(), "malformed_policy_file")
    cards: dict[str, list[tuple[dict[str, Any], str]]] = {}
    for p in sorted((repo_root / "ideas").glob("*.md")):
        if p.name.lower() in {"readme.md", "index.md"}:
            continue
        meta, body = load_markdown(p)
        if meta and meta.get("id"):
            cards.setdefault(str(meta["id"]), []).append((meta, body))

    unique: dict[str, dict[str, Any]] = {}
    for iid, found in sorted(cards.items()):
        if len(found) > 1:
            cat.problem(iid, "card", iid, "duplicate_idea_id")
            continue
        meta, body = found[0]
        unique[iid] = meta
        statement = statement_of(body)
        cat.claims[iid] = text_hash(statement) if statement else ""
        cat.lifecycle[iid] = str(meta.get("status", ""))

    for iid, meta in unique.items():
        evidence = meta.get("evidence") or []
        derivations = meta.get("derivations") or []
        if not isinstance(evidence, list):
            cat.problem(iid, "evidence", "*", "malformed")
            evidence = []
        if not isinstance(derivations, list):
            cat.problem(iid, "derivation", "*", "malformed")
            derivations = []
        for n, att in enumerate(evidence):
            reason = _root_problem(repo_root, cat, iid, att)
            if reason:
                cat.problem(iid, "evidence", n, reason)
            else:
                cat.roots.add(f"{iid}/{att.get('polarity', 'positive')}")
        ids = [str(r.get("id", "")) if isinstance(r, dict) else "" for r in derivations]
        for n, rule in enumerate(derivations):
            name = ids[n]
            if not name:
                cat.problem(iid, "derivation", n, "malformed")
                continue
            if ids.count(name) > 1:
                cat.problem(iid, "derivation", name, "duplicate_rule_id")
                continue
            reason = _rule_problem(repo_root, cat, iid, rule)
            if reason:
                cat.problem(iid, "derivation", name, reason)
                continue
            premises = frozenset(f"{q['idea']}/{q.get('polarity', 'positive')}" for q in rule["premises"])
            cat.rules[f"{iid}#{name}"] = (premises, f"{iid}/{rule.get('polarity', 'positive')}")
    return cat


def build_certificate(cat: Catalog) -> dict[str, Any]:
    closure = close(cat.roots, cat.rules)
    support: dict[str, Any] = {}
    for lit in sorted(closure):
        rank, rid = closure[lit]
        entry: dict[str, Any] = {"claim_hash": cat.claims[lit.rsplit("/", 1)[0]], "rank": rank}
        if rid is not None:
            entry["rule"] = rid
            entry["premises"] = sorted(cat.rules[rid][0])
        support[lit] = entry
    return {
        "version": 1,
        "states": {iid: support_state(closure, iid) for iid in sorted(cat.claims)},
        "support": support,
        "inactive": cat.problems,
    }


def describe(certificate: Mapping[str, Any], idea_id: str) -> str:
    """One-line support summary of an idea, for writers and publication checks."""
    state = certificate["states"].get(idea_id, "unresolved")
    reasons = sorted(f"{p['kind']} {p['ref']}: {p['reason']}" for p in certificate["inactive"] if p["idea"] == idea_id)
    return state + (f" (inactive: {'; '.join(reasons)})" if reasons else "")


def diff_states(old: Mapping[str, Any] | None, new: Mapping[str, Any]) -> list[str]:
    before = (old or {}).get("support")
    before = before if isinstance(before, dict) else {}
    after = new["support"]
    return [f"lost support: {lit}" for lit in sorted(set(before) - set(after))] + [
        f"gained support: {lit}" for lit in sorted(set(after) - set(before))
    ]


def read_certificate(repo_root: Path) -> dict[str, Any] | None:
    path = repo_root / CERTIFICATE_FILE
    if not path.exists():
        return None
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError:  # e.g. merge markers; the file is generated, so index rewrites it
        return None
    return data if isinstance(data, dict) else None
