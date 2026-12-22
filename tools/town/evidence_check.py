"""Independent checker for catalog/evidence.yml.

It re-reads the idea cards and recomputes every hash with its own code; it does
not import town.evidence, so a defect there is not inherited here. Only the
frontmatter parser is shared.

Accepted certificates are exactly those whose supported set is the least fixed
point: strict rank descent shows each listed literal has a finite derivation,
and root inclusion plus rule closure show nothing derivable is missing.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import yaml

from .frontmatter import load_markdown

_SIGNS = ("positive", "negative")
_HEADINGS = ("Notes:", "Rationale / derivation:", "Implications / tests:", "Links:")


def _sha(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _claim_hash(body: str) -> str:
    _, found, rest = ("\n" + body).partition("\nAtomic idea statement:")
    if not found:
        return ""
    kept = []
    for n, line in enumerate(rest.split("\n")):
        if n and line.strip() in _HEADINGS:
            break
        kept.append(line.strip() if n == 0 else line.rstrip())
    text = "\n".join(kept).strip()
    return _sha(text.encode("utf-8")) if text else ""


def _bound(root: Path, ref: Any, folders: tuple[str, ...] = ()) -> bool:
    """True if ref = {path, sha256} names an in-repo, public file with that content."""
    if not isinstance(ref, dict) or not isinstance(ref.get("path"), str):
        return False
    base = root.resolve()
    try:
        path = (base / ref["path"]).resolve()
    except (OSError, ValueError):
        return False
    if not path.is_relative_to(base) or "private" in path.relative_to(base).parts or not path.is_file():
        return False
    if folders and not any(path.is_relative_to(base / f) for f in folders):
        return False
    return ref.get("sha256") == _sha(path.read_bytes())


def _read_repository(root: Path) -> tuple[dict[str, str], set[str], dict[str, tuple[set[str], str]]]:
    """Return (claim hashes, admitted roots, admitted rules)."""
    policy_path = root / "ideas" / "evidence-policies.yml"
    policies = set()
    if policy_path.exists():
        try:
            data = yaml.safe_load(policy_path.read_text(encoding="utf-8"))
        except yaml.YAMLError:
            data = None
        names = data.get("policies") if isinstance(data, dict) else None
        if isinstance(names, (dict, list)):
            policies = set(map(str, names))

    cards: dict[str, list[tuple[dict, str]]] = {}
    for p in (root / "ideas").glob("*.md"):
        if p.name.lower() not in ("readme.md", "index.md"):
            meta, body = load_markdown(p)
            if meta and meta.get("id"):
                cards.setdefault(str(meta["id"]), []).append((meta, body))
    metas = {i: c[0][0] for i, c in cards.items() if len(c) == 1}
    claims = {i: _claim_hash(cards[i][0][1]) for i in metas}

    def current(idea: Any, digest: Any) -> bool:
        return isinstance(idea, str) and bool(claims.get(idea)) and claims[idea] == digest

    def admitted(item: Any) -> bool:
        return (
            isinstance(item, dict)
            and not item.get("withdrawn")
            and str(item.get("policy", "")) in policies
            and item.get("polarity", "positive") in _SIGNS
        )

    roots: set[str] = set()
    rules: dict[str, tuple[set[str], str]] = {}
    for iid, meta in metas.items():
        evidence = meta.get("evidence")
        for att in evidence if isinstance(evidence, list) else []:
            if not (admitted(att) and current(iid, att.get("claim_hash"))):
                continue
            source, cert = att.get("source"), att.get("certificate")
            if cert is None and isinstance(source, dict):
                doc = source.get("doc")
                ok = (
                    isinstance(doc, str)
                    and doc not in ("", ".", "..")
                    and "/" not in doc
                    and bool(source.get("locator"))
                    and any((root / "vault" / k / doc / "doc.md").is_file() for k in ("owned", "references"))
                    and _bound(root, source, tuple(f"vault/{k}/{doc}" for k in ("owned", "references", "raw")))
                )
            else:
                ok = source is None and _bound(root, cert)
            if ok:
                roots.add(f"{iid}/{att.get('polarity', 'positive')}")

        derivations = meta.get("derivations")
        derivations = derivations if isinstance(derivations, list) else []
        names = [str(r.get("id", "")) for r in derivations if isinstance(r, dict)]
        for rule in derivations:
            if not (admitted(rule) and current(iid, rule.get("claim_hash"))):
                continue
            name, premises = str(rule.get("id", "")), rule.get("premises")
            if not name or names.count(name) != 1 or not isinstance(premises, list) or not premises:
                continue
            if not all(
                isinstance(q, dict) and q.get("polarity", "positive") in _SIGNS and current(q.get("idea"), q.get("claim_hash"))
                for q in premises
            ):
                continue
            if _bound(root, rule.get("argument")):
                body = {f"{q['idea']}/{q.get('polarity', 'positive')}" for q in premises}
                rules[f"{iid}#{name}"] = (body, f"{iid}/{rule.get('polarity', 'positive')}")
    return claims, roots, rules


def check(repo_root: Path, certificate: Any) -> list[str]:
    """Return the list of defects; empty means the certificate is accepted."""
    if not isinstance(certificate, dict) or certificate.get("version") != 1:
        return ["certificate missing or of unknown version"]
    support, states = certificate.get("support"), certificate.get("states")
    if not isinstance(support, dict) or not isinstance(states, dict):
        return ["certificate needs 'support' and 'states' mappings"]
    if not all(isinstance(key, str) for key in [*support, *states]):
        return ["literals and idea ids must be strings"]

    claims, roots, rules = _read_repository(repo_root)
    errors: list[str] = []
    ranks: dict[str, int] = {}
    for lit, entry in support.items():
        rank = entry.get("rank") if isinstance(entry, dict) else None
        if type(rank) is not int or rank < 0:
            errors.append(f"{lit}: rank must be a non-negative integer")
        else:
            ranks[lit] = rank

    for lit, rank in ranks.items():
        entry = support[lit]
        idea = lit.rsplit("/", 1)[0]
        if not claims.get(idea) or entry.get("claim_hash") != claims[idea]:
            errors.append(f"{lit}: claim hash does not match the card")
        if lit in roots:
            if rank != 0 or "rule" in entry:
                errors.append(f"{lit}: an attested root has rank 0 and no rule")
            continue
        rid = entry.get("rule")
        if not isinstance(rid, str) or rid not in rules:
            errors.append(f"{lit}: no current attestation and no admitted rule {rid!r}")
            continue
        premises, head = rules[rid]
        if head != lit:
            errors.append(f"{lit}: rule {rid} concludes {head}")
        listed = entry.get("premises")
        if not isinstance(listed, list) or sorted(map(str, listed)) != sorted(premises):
            errors.append(f"{lit}: premises differ from rule {rid}")
        for p in sorted(premises):
            if p not in ranks:
                errors.append(f"{lit}: premise {p} is not certified")
            elif ranks[p] >= rank:
                errors.append(f"{lit}: rank {rank} does not exceed rank {ranks[p]} of premise {p}")

    for b in sorted(roots - set(support)):
        errors.append(f"{b}: attested root missing from the certificate")
    for rid, (premises, head) in sorted(rules.items()):
        if head not in support and premises <= set(support):
            errors.append(f"{head}: derivable by {rid} but missing from the certificate")

    names = {
        (False, False): "unresolved",
        (True, False): "supported_under_recorded_evidence",
        (False, True): "contrary_evidence_supported",
        (True, True): "disputed",
    }
    expected = {i: names[(f"{i}/positive" in support, f"{i}/negative" in support)] for i in claims}
    for iid in sorted(set(expected) | set(states)):
        if states.get(iid) != expected.get(iid):
            errors.append(f"{iid}: state {states.get(iid)!r}, expected {expected.get(iid)!r}")
    return errors
