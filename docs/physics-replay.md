# Which physics conclusions lose their last support?

Run `python3 tools/replay_physics.py` from the checkout with PyYAML installed.
The [pilot](https://github.com/arivero/fixedpoint/issues/2) reads two local YAML
files, builds temporary idea catalogs and removes them on exit. It makes no
network requests and needs neither source checkout. Run its tests with
`cd tools && python3 -m unittest tests.test_replay_physics`.

## Results under the pilot assumptions

| Change from the original catalog | What loses support | What survives |
|---|---|---|
| Remove the canonical square-root field | `square → masses → ratio` | Physical normalization, the stationary shape calculation, the kinetic-norm counterexample and all chain results |
| Remove the eleven-bond Fock calculation | `f11 → agreement` | `local11 → c11 → through11`, including the exact value −1481645819/18593344000. The other five lengths and the nonet results also survive. |
| Move the inverse theorem from `e73780d` to `7f4596e` with identical file bytes | `norm → masses → ratio` | The physical field assumption, the stationary shape calculation, the kinetic-norm counterexample and all chain results |

The [normalization theorem](https://github.com/arivero/physres2/blob/e73780df799bc852f7b3d5c2b1d3a2f396fd8b65/results/inverse-yukawa/README.md#L43-L75)
gives a common product of the Yukawa magnitude and the corresponding family
entry. The [sextic calculation](https://github.com/arivero/physres2/blob/7f4596e887922c05ecefc48b2108f512c80fa649/results/sextic-nonet/README.md#L11-L55)
needs a separate physical field and a matching assumption to turn the
stationary shape into a mass ratio of 2/3. Withdrawing that field makes the
prediction unresolved. A specific allowed sextic supplies contrary evidence
against protection by the kinetic norm alone. Protection by a larger symmetry
remains unresolved.

In the one-flavour static chain the [leading splitting](https://github.com/arivero/qcdstring/blob/86596ccff59b75b8433806d882b407256e4ea18e/outputs/contemporary-staggered-string-breaking/paper.md#L103-L111)
sets the normalization. The pilot records Fock calculations for 1, 3, 5, 7,
9 and 11 bonds and a separate local sum at 11. The two methods share the
Hamiltonian and conventions. Their agreement needs both calculations. Either
one supplies the eleven-bond number. Removing both also removes the six-length
summary. The [general correction](https://github.com/arivero/qcdstring/blob/602a0d95d8bb47cc6c9439dcc700b60cb07e17e8/outputs/contemporary-staggered-string-breaking/backtrack.md#L5-L27)
has a proposed derivation in the source. Here it enters only as a citation
to test what the finite checks imply. The formula and the assertion that its
residual vanishes imply each other, with no attested starting point. Neither
the finite values nor the cycle certify all odd lengths.

## What was admitted

[Records](../tools/fixtures/physics.yml) name a repository, full commit, file,
source SHA-256, locator, hypotheses and precise proposition. Each claim also
records its type, review status and, for roots, a short argument, scenario
assumption or three rational summands. The replay adds those summands exactly.
The metadata digests were taken from `git show REV:FILE` at fixture preparation.
The offline run checks the pinned records. Reproducing the Fock states or
auditing the theorem requires the cited sources.

[The lock](../tools/fixtures/physics-lock.yml) fixes each evidence record and
each argument together with its head and named, hashed premises. Replay encodes
these as sorted, compact, UTF-8 JSON within YAML files, with one trailing
newline. Changing the revision alone changes both the statement identity and
the bound artifact. The inverse theorem and the substitution rule then both
fail their frozen hashes, even for the [same file at the later commit](https://github.com/arivero/physres2/blob/7f4596e887922c05ecefc48b2108f512c80fa649/results/inverse-yukawa/README.md).
Renewal requires explicit review and a lock change. Hashes provide no signature.

The temporary `fixture-review` policy models acceptance of read arguments,
checked sums and an explicit scenario assumption. These records carry no owner
attestation. With the actual checkout policy the test admits zero entries.
Citations, ticket states and questions never enter as roots. Fixture aliases
exist only in the temporary catalog. The two physical models have independent
premises, so withdrawing evidence in one cannot affect the other.

Each withdrawal starts from the same baseline. The [existing engine](evidence.md)
retracts roots and rules incrementally. The pilot compares all surviving ranks
and chosen rules to a fresh build and runs the independent checker against
the temporary files. It also checks that the old certificate fails after
changes to support. The output shows one derivation per loss and any
replacement certificate selected by the engine.
