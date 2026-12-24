# Governance Records

`slop-detector --governance` and `slop-detector verify-governance` were removed
in 3.25.0. Calling either prints where it went and exits `2`.

They were meant to leave a record of a run that someone else could check
later. The record carried a hash of itself and the number of findings, but not
the findings or the score, so its result could not be computed again. `snapshot` and `prove` now
do that job:

| The record was meant to | Now |
|---|---|
| show that it was not altered | `self_digest` of the snapshot |
| say what was analyzed | the path and SHA-256 of every analyzed file, the findings, the detector and engine versions, the configuration fingerprint |
| let the score be computed again | the score of each Python file, the values it came from and the weights; `prove` computes it again and refuses a snapshot that does not add up |
| fail a build on a bad result | `--ci-mode hard` ([CI_CD.md](CI_CD.md)) |

```bash
slop-detector snapshot . -o before.json
# change the code
slop-detector prove . --before before.json
```

See [AI_WORK_ORDER.md](AI_WORK_ORDER.md) for the receipt and its limits. A
snapshot does not say who made it, and none of this is a compliance
certification.

An existing `.cr-ep/` folder is no longer read or written; it can be deleted.
