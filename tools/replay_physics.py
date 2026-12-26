"""Offline cross-repository replay. Only a temporary idea catalog is written."""
from __future__ import annotations

import json
import re
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from town import evidence as ev
from town.evidence_check import check
from town.frontmatter import save_markdown

FIXTURES = Path(__file__).parent / "fixtures"
POLICY = "fixture-review"
REVIEWS = {"theorem": "read", "counterexample": "read", "assumption": "assumed",
           "calculation": "checked"}


def read(name="physics"):
    return yaml.safe_load((FIXTURES / f"{name}.yml").read_text(encoding="utf-8"))


def encode(record):
    # Stable single-line YAML (JSON subset), independent of PyYAML wrapping.
    return json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def statement(data, claim):
    source = data["sources"][claim["source"]]
    if not (source["repository"] and source["file"] and claim["locator"]
            and re.fullmatch("[a-f0-9]{40}", source["revision"])
            and re.fullmatch("[a-f0-9]{64}", source["sha256"])
            and claim["proposition"] and claim["given"]):
        raise ValueError("incomplete or mutable source record")
    return encode({"source": source, "locator": claim["locator"], "proposition": claim["proposition"],
                   "hypotheses": [data["hypotheses"][h] for h in claim["given"]]})


def materialize(root, data, withdrawn=(), fixture_policy=True):
    """Project the pilot into the existing card format, with frozen evidence hashes."""
    pins = read("physics-lock")
    claims = data["claims"]
    rules = data["rules"]
    if not all(re.fullmatch("[a-z][a-z0-9-]*", k) for k in (*claims, *rules)):
        raise ValueError("invalid fixture alias")
    (root / "ideas").mkdir()
    (root / "records").mkdir()
    if fixture_policy:
        (root / ev.POLICY_FILE).write_text(f"policies:\n  {POLICY}: isolated pilot only\n")
    else:
        production = Path(__file__).resolve().parents[1] / ev.POLICY_FILE
        (root / ev.POLICY_FILE).write_bytes(production.read_bytes())

    statements = {key: statement(data, item) for key, item in claims.items()}

    def ref(key):
        return {"idea": key, "claim_hash": ev.text_hash(statements[key]), "polarity": "positive"}

    def artifact(name, record):
        path = f"records/{name}.yml"
        (root / path).write_text(encode(record) + "\n", encoding="utf-8")
        return {"path": path, "sha256": pins[name]}

    for key, item in claims.items():
        meta = {"id": key, "title": key, "status": "seed", "sources": [],
                "created": "2026-12-26", "updated": "2026-12-26", "derivations": []}
        if item["type"] in REVIEWS and item["review"] == REVIEWS[item["type"]]:
            if not item["evidence"]:
                raise ValueError(f"{key} lacks evidence")
            if item["type"] == "calculation":
                total = Fraction(item["proposition"].split(" = ")[1])
                if len(item["evidence"]) != 3 or sum(map(Fraction, item["evidence"])) != total:
                    raise ValueError(f"{key} arithmetic mismatch")
            certificate = artifact("root-" + key, {"statement": statements[key], "entry": item})
            meta["evidence"] = [{"claim_hash": ref(key)["claim_hash"], "policy": POLICY,
                                 "polarity": item.get("polarity", "positive"),
                                 "withdrawn": key in withdrawn, "certificate": certificate}]
        for name, rule in rules.items():
            if rule["head"] != key or rule["review"] != "read" or not rule["argument"]:
                continue
            premises = [ref(p) for p in rule["premises"]]
            bound = artifact("rule-" + name, {"rule": rule, "head": ref(key), "premises": premises})
            meta["derivations"].append({"id": name, "claim_hash": ref(key)["claim_hash"],
                                        "policy": POLICY, "premises": premises, "argument": bound})
        save_markdown(root / "ideas" / f"{key}.md", meta, "Atomic idea statement:\n" + statements[key])


def replay(data, withdrawn=(), before=None, fixture_policy=True):
    """Independently reload a fresh catalog for every scenario, including deletions."""
    with TemporaryDirectory() as work:
        root = Path(work)
        materialize(root, data, withdrawn, fixture_policy)
        cat = ev.load_catalog(root)
        cert = ev.build_certificate(cat)
        if errors := check(root, cert):
            raise ValueError(errors)
        if before:
            old, previous = before
            if not cat.roots <= old.roots or not cat.rules.items() <= old.rules.items():
                raise ValueError("scenario adds evidence")
            changed = ev.retract(ev.close(old.roots, old.rules), old.roots, old.rules,
                                 old.roots - cat.roots, old.rules.keys() - cat.rules.keys())
            rebuilt = {lit: (e["rank"], e.get("rule")) for lit, e in cert["support"].items()}
            if changed != rebuilt:
                raise ValueError("incremental certificate differs from rebuild")
            if previous["support"] != cert["support"] and not check(root, previous):
                raise ValueError("checker accepted obsolete certificate")
        return cat, cert


def name(lit):
    return lit.removesuffix("/positive")


def proof(lit, support):
    entry = support[lit]
    if "rule" not in entry:
        return name(lit)
    inputs = " & ".join(proof(p, support) for p in entry["premises"])
    return f"({inputs}) -> {name(lit)}"


def main():
    data = read()
    base = replay(data)
    if base[0].problems:
        raise ValueError(base[0].problems)
    old = base[1]["support"]
    print("Fixture policy only. The following claims have no support in either direction.")
    print(" ", ", ".join(k for k, s in base[1]["states"].items() if s == "unresolved"))
    print("Two paths to c11 use f11 and local11. Only f11 is chosen initially.")
    moved = deepcopy(data)
    moved["sources"]["inverse"]["revision"] = data["sources"]["nonet"]["revision"]
    for title, records, removed in [
        ("Withdraw the square-root assumption", data, {"square"}),
        ("Withdraw the eleven-bond Fock check", data, {"f11"}),
        ("Move the inverse theorem to the later revision, identical file", moved, set()),
    ]:
        cat, cert = replay(records, removed, base)
        new = cert["support"]
        print("\n" + title)
        for lit in sorted(old.keys() - new.keys()):
            print("  Lost      ", proof(lit, old))
        for lit in sorted(new):
            if new[lit].get("rule") != old[lit].get("rule"):
                print("  Rederived ", proof(lit, new))
        print("  Survive   ", ", ".join(map(name, sorted(new))))
        print("  Inactive  ", ", ".join(f"{p['idea']} ({p['reason']})" for p in cat.problems))
    print("\nIncremental ranks and rules agree with fresh builds. Independent checks passed.")


if __name__ == "__main__":
    main()
