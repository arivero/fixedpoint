# Grounded evidence closure

Which idea claims have a finite argument that starts from attested evidence? Ideas that only support each other in a circle must come out unsupported, also after the evidence behind a circle is withdrawn.

The mathematics on this page is standard: least fixed points of propositional Horn clauses with counter-based propagation (Dowling and Gallier, 1984), and delete-and-rederive view maintenance (DRed; Gupta, Mumick and Subrahmanian, 1993). The file format, the admission and hash bindings and the certificate checker are specific to this repository. The text and the code are unreviewed.

Support means derivability from the admitted entries. Truth of a claim needs true roots and truth-preserving rules, which this computation cannot establish.

## Model

A literal is an idea claim with a polarity, written `idea_id/positive` or `idea_id/negative`. $L$ is the finite set of literals, $B \subseteq L$ the attested roots, $\mathcal R$ the set of active rules $P_r \to h_r$ with $P_r \subseteq L$ non-empty. All premises of a rule are required; several rules with one head are alternatives. A missing literal is never used as a premise. Set

$$
T_B(S) = B \cup S \cup \{ h_r : r \in \mathcal R,\ P_r \subseteq S \}, \qquad S_0 = B, \qquad S_{k+1} = T_B(S_k).
$$

**Theorem.** The chain stabilizes after at most $|L|$ strict steps at the least rule-closed set $S_\star$ containing $B$, and $S_\star$ consists of the literals that have a finite derivation tree with leaves in $B$ and rules of $\mathcal R$ at the internal nodes.

*Proof.* The chain increases inside the finite set $L$, so it stabilizes, and its limit is rule-closed. If $U$ is rule-closed and contains $B$, induction on $k$ gives $S_k \subseteq U$. Induction on the first stage containing a literal builds its derivation tree; induction on the height of a tree places its root in some $S_k$.

## Certificate

Each supported literal carries a rank and, unless it is a root, one rule:

$$
\mathrm{rank}(b) = 0 \quad (b \in B), \qquad \mathrm{rank}(h_r) > \max_{p \in P_r} \mathrm{rank}(p).
$$

A set $S$ with such ranks satisfies $S \subseteq S_\star$ (induction on rank: a cycle cannot descend forever). If $S$ also contains every root and is closed under every active rule, then $S_\star \subseteq S$. `townctl.py check-evidence` tests both directions, recomputing all hashes with code separate from the builder (the YAML frontmatter parser is the one shared part).

The builder records the least rank, which is the first $k$ with the literal in $S_k$, and among the rules attaining it the smallest rule name. The certificate is therefore a function of $B$ and $\mathcal R$ alone, independent of file discovery order.

## Algorithms

**Rebuild** (used by `townctl.py index`): put the roots in a queue; each rule counts its unmet distinct premises; a rule whose counter reaches zero derives its head. First-in first-out order visits literals by non-decreasing rank. Each literal is queued once and each premise incidence consumed once, so propagation is linear in $|L| + |\mathcal R| + \sum_r |P_r|$ after sorting; hashing is extra.

**Incremental retraction** (`town.evidence.retract`, a library function): delete the removed roots and the heads of removed rules, then every head of a rule with a deleted premise, keeping the remaining roots. No rule concluding a surviving derived literal has a deleted premise, and surviving roots keep rank 0, so ranks and chosen rules of the survivors are unchanged. Then rederive the deleted literals from the survivors in order of rank. The result equals a rebuild, certificate included; the tests compare the two on random rule systems.

Local reference counting fails here: with a root $R$ and rules $R \to A$, $A \to B$, $B \to A$, removing $R$ leaves $A$ and $B$ counting each other. Reachability fails for conjunctions: with $R \land B \to A$ and $A \to B$, only $R$ is supported.

## Support states

| positive supported | negative supported | state |
|---|---|---|
| no | no | `unresolved` |
| yes | no | `supported_under_recorded_evidence` |
| no | yes | `contrary_evidence_supported` |
| yes | yes | `disputed` |

A contradiction adds no inference rule. A disputed literal is still a member of $S_\star$, so rules that name it as a premise still fire, and their conclusions are not marked as resting on a disputed claim. The lifecycle `status` field is kept and reported separately; it has no effect on support.

## File format

Policies under which entries are admitted are listed in `ideas/evidence-policies.yml`. An idea card may add:

```yaml
evidence:                      # attested roots for this claim
  - polarity: positive         # or negative
    claim_hash: sha256:...     # townctl.py hash --idea <idea_id>
    policy: owner-review
    source:                    # a file under vault/{owned,references,raw}/<doc>/
      doc: doc_YYYYMMDD_xxxxxxxx
      locator: section 2
      path: vault/owned/doc_YYYYMMDD_xxxxxxxx/transcript.md
      sha256: sha256:...       # townctl.py hash --file <path>
    # or, in place of source:  certificate: {path: ..., sha256: ...}
derivations:                   # rules concluding this claim
  - id: from-lemma             # unique within the card
    polarity: positive
    claim_hash: sha256:...
    policy: owner-review
    premises:
      - {idea: idea_YYYYMMDD_xxxxxxxx, polarity: positive, claim_hash: sha256:...}
    argument: {path: lab/notebooks/nb_....md, sha256: sha256:...}
```

The claim hash covers the text after `Atomic idea statement:` up to the next card heading (`Notes:`, `Rationale / derivation:`, `Implications / tests:`, `Links:`). Editing the statement makes attestations and rules that name it stale until renewed; editing notes does not. `withdrawn: true`, or deleting an entry, retracts it. Files under `private/` cannot be bound. For reference-only documents the bound file is the metadata record, so no full text enters the repository.

A certificate file named under `certificate` is bound by hash and admitted by policy; no proof checker is run on it. An admission does not sign the entry itself, so changes to a premise list are reviewed through the commit diff.

## Outputs

`townctl.py index` writes `catalog/evidence.yml` and `catalog/evidence.md`, adds a `support` column to `catalog/ideas.md`, and prints literals that gained or lost support since the previous run. `townctl.py lint` fails on malformed entries, a malformed policy file, unknown premise ids and duplicate idea or rule names, and warns on stale, withdrawn or unadmitted entries. `evaluate_post` and the blog drafting prompt show the support state of each cited idea.
