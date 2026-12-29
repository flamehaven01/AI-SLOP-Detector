# Validation

## Current Status

AI-SLOP-Detector has not been independently validated (as of 3.25.0). The
first results of an independent validation track (labels written by people,
precision and recall per rule) are planned; see the
[roadmap](../ROADMAP.md#independent-validation-first-results-pending-then-every-release).

The scoring model (geometric mean aggregation, AST distribution fingerprinting,
structural coherence) is mathematically coherent and deterministic. The design
decisions are reasoned. But "reasoned design" is not the same as "empirically
validated."

Internal self-testing — running the tool on its own codebase, or on hand-crafted
test fixtures — does not constitute validation. The benchmark artifacts and the
tool share the same author, the same assumptions, and the same definition of what
"slop" looks like. That circularity cannot be resolved from the inside.

What self-dogfooding *does* provide is regression detection. For example, the
v3.8.7 false-positive reduction pass intentionally used self-scan only as an
operational sanity check: hotspot count, weighted deficit score, and specific
file-level findings were expected to move in a direction consistent with the
boundary fixes, but that movement is still not evidence of independent
validation.

---

## What Independent Validation Requires

**1. External institution**
An organization with no stake in the outcome: a university research group,
an independent software quality lab, or an open-source community effort.
Not affiliated with Flamehaven.

**2. Independent system environment**
The evaluation must be designed without the project's own internal
frameworks and terminology shaping the methodology. Internal
frameworks create blind spots — concepts that look rigorous within the
framework but have not been tested against alternatives.

**3. Reproducible, deterministic evaluation engine**
The tool already satisfies this: given the same input file, it produces
the same output on any machine. This is a prerequisite, not a claim.

**4. Peer review**
Reviewers with expertise in static analysis, software quality measurement,
or ML-based code evaluation — who are willing to challenge the methodology,
not just verify the arithmetic.

**5. Published results including failures**
Any publication must include cases where the tool underperformed, produced
false positives, or where a release's changes made no measurable difference
compared to the one before. Reporting only positive results is its own form of
distortion.

---

## What We Do Not Yet Know

- Whether geometric mean aggregation produces fewer false positives than
  arithmetic mean on real-world codebases outside the development environment.
- How often each rule's findings are right (precision) and how many real
  cases it misses (recall) on code it was not built on, as judged by people.
- Whether the AST node type distribution is a meaningful structural signal, or
  whether it correlates with confounds (file size, module type, coding style).
- Whether structural coherence (MST max-edge distance between file distributions)
  separates hollow or scaffolded projects from complete ones better than a
  simpler baseline. Our own check for
  3.25 found that it does not, so reports for people no longer show it
  ([limits](GUIDE.md#structural-coherence-level)).

The tool does not tell whether code was written by an AI; it reports static
signals in the code itself, so authorship is not what a validation measures.

These are open questions. They are listed here so that users and potential
contributors know what has and has not been claimed.

---

## Contributing to Validation

If you are interested in running an independent evaluation:

- The tool is deterministic and CLI-driven: `slop-detector --project ./src --json`
- JSON output includes all intermediate scores (LDR, inflation, DDC, pattern counts,
  structural coherence, per-file DCF) for external analysis
- Findings labeled by people as right or wrong, and hollow code the tool
  missed, would allow direct measurement of precision and recall per rule
- Comparison against other static analysis tools (pylint, flake8, radon) on the
  same dataset would establish whether the tool adds signal beyond existing tools

Open an issue on GitHub if you are running such an evaluation. We will not
pre-announce results we do not have.
