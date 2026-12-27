"""The AI work order: the AI report `ai-slop-report/1` as one Markdown document
an agent reads to verify, fix or reject, prove and report every item
(docs/REPORTS.md 7). Not for people: fixed section order, exact identifiers,
the rules stated once, then one block per item with its code.

It is built from the validated records (`ai_report.build_records`), so it
cannot disagree with the JSON Lines. The contract follows the user's handoff
form: precedence, tags on every content line, explicit empty values, and a
self-falsifier per item (the file's SHA-256).
"""

from __future__ import annotations

import ast
import hashlib
import re
from itertools import groupby
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from slop_detector import ai_report
from slop_detector.ai_report import MISSING
from slop_detector.renderer_glossary import CI_BLOCKERS
from slop_detector.report_view import build_report_view
from slop_detector.work_order_rules import MODES, Ruleset
from slop_detector.work_order_rules import SCHEMA as RULESET_SCHEMA

# The work order's own format: /2 since S2 (families, FILES, `#### W` items);
# its items are `ai-slop-report/1` records, named beside it in the header.
FORMAT = "ai-slop-work-order/2 markdown work order"
SNIPPET_LINES = 20  # code shown per item; the full span is named so the agent can read the rest
_RANK = {
    "critical": 0,
    "high": 1,
    None: 2,
    "medium": 3,
    "low": 4,
}  # report_view._PRIORITY, candidates third


def _one_line(value: Any) -> str:
    """Text from the analyzed repository on one Markdown line (S5-G2): a line
    break is shown as a visible backslash-n, so it can never open a section
    or an item block. Code excerpts need no such step: each of their lines
    starts with its line number, and a fence closes only on a line that
    starts with backticks."""
    text = str(value).replace(chr(13) + chr(10), chr(10)).replace(chr(13), chr(10))
    return text.replace(chr(10), chr(92) + "n")


def _claim_question(promise: Dict[str, Any], rules: Ruleset) -> str:
    return rules.claim.question.format(
        looked_for=_one_line(promise["looked_for"]),
        why=_one_line(promise["why"]),
        resolves=_one_line(promise["resolves"]),
    )


def _rules(items: List[Dict[str, Any]], rules: Ruleset) -> List[str]:
    """The VERIFY question of every rule present, stated once (from the ruleset)."""
    seen = sorted({(r["rule"], r["kind"]) for r in items})
    out = ["## RULES [NORM]", "VERIFY question per rule (an item block names its rule):"]
    for rule, kind in seen:
        line = (
            rules.claim.rules_line
            if rule == "claim_without_mechanism"
            else rules.question(rule, kind)
        )
        out.append(f"- {rule}: {line}")
    return out + [""]


def _shape(evidence: Any) -> str:
    """The evidence sentence with quoted names and numbers replaced: findings
    that read alike whatever function, parameter or value they name."""
    text = re.sub(r"'[^']*'|\"[^\"]*\"|`[^`]*`", "<n>", str(evidence or ""))
    return re.sub(r"\d+(\.\d+)?", "<d>", text)


def _family_key(record: Dict[str, Any]) -> Tuple[str, ...]:
    """S2: what the items of one family share. Severity stands in for the
    fix-risk tier until S1 adds one; the channel state decides HOLD."""
    return (
        record["kind"],
        record["rule"],
        str(record["severity"]),
        str(record["fix"]),
        str(record["channel_state"]),
        _shape(record["evidence"]),
    )


def _grouped(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Priority order (severity, candidates third), then the items of one
    family together, families in the order they first appear. Every later
    step (budget tiers, blocks, backlog) uses this one order."""
    first: Dict[Tuple[str, ...], int] = {}
    for i, record in enumerate(items):
        first.setdefault(_family_key(record), i)
    return sorted(items, key=lambda r: (_RANK.get(r["severity"], 5), first[_family_key(r)]))


def _file_refs(items: List[Dict[str, Any]]) -> Dict[str, str]:
    """B01, B02, ... per file, in the order of the items."""
    refs: Dict[str, str] = {}
    for record in items:
        refs.setdefault(record["file"], f"B{len(refs) + 1:02d}")
    return refs


def _source(root: Path, rel: str) -> Tuple[Optional[str], str]:
    """(text, sha256) of the file as it is now, to compare with the scan-time
    hash; (None, MISSING) when unreadable."""
    try:
        data = (root / rel).read_bytes()
    except OSError:
        return None, MISSING
    return data.decode("utf-8-sig", errors="replace"), hashlib.sha256(data).hexdigest()


def _span(text: str, line: int) -> Tuple[int, int, str]:
    """The innermost function or class holding `line`, else the line itself."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return line, line, ""
    best: Tuple[int, int, str] = (line, line, "")
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start = min([node.lineno] + [d.lineno for d in node.decorator_list])
            end = getattr(node, "end_lineno", None) or node.lineno
            if start <= line <= end and (not best[2] or end - start <= best[1] - best[0]):
                best = (start, end, node.name)
    return best


def _shown(start: int, end: int, line: int, tier: str) -> List[int]:
    """The lines of the span an excerpt shows: all of them (T1, `full`), the
    signature and the evidence line with its neighbours (T2, `evidence`), or
    the first SNIPPET_LINES and the evidence (`capped`, no budget given)."""
    if tier == "full":
        return list(range(start, end + 1))
    if tier == "evidence":
        return sorted({start} | set(range(max(start, line - 1), min(end, line + 1) + 1)))
    shown = list(range(start, min(end, start + SNIPPET_LINES - 1) + 1))
    if line not in shown:
        shown += list(range(max(line - 2, shown[-1] + 1), min(line + 2, end) + 1))
    return shown


# Fence names that differ from the language registry's name (JS/TS family).
_FENCE_BY_SUFFIX = {".py": "python", ".ts": "typescript", ".tsx": "tsx", ".jsx": "jsx"}


def _fence(rel: str) -> str:
    """The code block language of a file: Python, else the registered
    language of its extension (javascript, go, rust, ...), else none."""
    from slop_detector import language_registry

    suffix = Path(rel).suffix.lower()
    adapter = language_registry.spec_for_suffix(suffix)
    return _FENCE_BY_SUFFIX.get(suffix) or (adapter.name if adapter else "")


def _target_name(target: str) -> str:
    """The target's name; a relative target with no name (the dot) as written."""
    path = Path(target)
    return path.name or (target if not path.is_absolute() else MISSING)


def _code(text: Optional[str], line: int, rel: str, tier: str = "capped") -> List[str]:
    if text is None:
        return ["code [FACT]: MISSING (file not readable)"]
    lines = text.splitlines()
    start, end, name = _span(text, line)
    shown = _shown(start, end, line, tier)
    width = len(str(end))
    out = [
        f"span [FACT]: {_one_line(rel)}:{start}-{end}" + (f" `{name}`" if name else ""),
        "```" + _fence(rel),
    ]
    previous = None
    for n in shown:
        if previous is not None and n != previous + 1:
            out.append(f"{'':>{width}}| ... lines {previous + 1}-{n - 1} not shown")
        out.append(f"{n:>{width}}| {lines[n - 1] if n <= len(lines) else ''}")
        previous = n
    if shown[-1] < end:
        out.append(
            f"{'':>{width}}| ... lines {shown[-1] + 1}-{end} not shown (read {rel}:{start}-{end})"
        )
    elif tier == "evidence" and len(shown) < end - start + 1:
        out.append(
            f"{'':>{width}}| ... the rest of {start}-{end} not shown (read {rel}:{start}-{end})"
        )
    out.append("```")
    return out


def _measurement(header: Dict[str, Any], view: Any) -> List[str]:
    sem, claims, m = view.semantic, header["claims"], header["measurement"]
    sev = " ".join(f"{k} {v}" for k, v in header["severity"].items())
    undecided = ", ".join(
        f"{k} {v}" for k, v in sorted(claims["undecided_by_reason"].items(), key=lambda kv: -kv[1])
    )
    unknown = ", ".join(
        f"{k} {v}" for k, v in sorted(sem.unknown_reasons.items(), key=lambda kv: -kv[1])
    )
    rows = [
        "| channel | state | denominator |",
        "|---|---|---|",
        f"| pattern | {m['pattern']} | {header['files']} files; {header['findings']} findings ({sev}) |",
        f"| hollow | {m['hollow']} | {sem.functions} functions; {sem.unknown} not decidable"
        + (f" ({unknown})" if unknown else "")
        + " |",
        f"| claims | {m['claims']} | {claims['extracted_claims']} docstring promises; supported {claims['supported']}, "
        f"delegated {claims['delegated_in_module']}, undecided {claims['undecided']}"
        + (f" ({undecided})" if undecided else "")
        + f", contradicted {claims['contradicted']} (candidates {claims['candidates']}, merged {claims['merged']}), "
        f"not evaluated {claims['not_evaluated']}, unmeasured {claims['unmeasured']} |",
        *_reader_rows(header.get("analysis_modes") or {}),
    ]
    nulls = []
    if header["not_parsed"]:
        names = ", ".join(_one_line(name) for name in header["not_parsed"])
        nulls.append(f"[NULL] not parsed (nothing in them was checked): {names}")
    if header["candidates"] == 0:
        nulls.append("[NULL] review candidates: 0 in the measured channels")
    if claims["contradicted"] == 0 and m["claims"] in ("MEASURED", "PARTIAL"):
        nulls.append("[NULL] claims contradicted: 0; an undecided promise is not a pass")
    for name, state in m.items():
        if state not in ("COMPLETE", "MEASURED"):
            nulls.append(
                f"[NULL] {name} channel {state}: its items are HOLD; 0 there means NOT-MEASURED"
            )
    return rows + [""] + nulls


def _reader_rows(modes: Dict[str, Any]) -> List[str]:
    """One channel row per non-Python language: the reader and the files it read
    (3.23.2), also when the files read without the syntax tree have no findings."""
    rows = []
    for language, info in sorted(modes.items()):
        files = info.get("files") or {}
        tree, fell_back = int(files.get("syntax_tree", 0)), int(files.get("fallback", 0))
        reasons = ", ".join(f"{k} {v}" for k, v in (info.get("fallback_reasons") or {}).items())
        rows.append(
            f"| reader: {language} | {info.get('mode')} | {tree + fell_back} files; "
            f"syntax tree {tree}, without it {fell_back}"
            + (f" ({reasons})" if reasons else "")
            + " |"
        )
    return rows


def _mode_lines(rules: Ruleset, mode: str) -> List[str]:
    """What this reader is for and may do (the ruleset's mode); an agent's
    preconditions start NOT-MEASURED, so the document alone never lets it act."""
    spec = getattr(rules.modes, mode)
    out = ["## AUTHORITY [NORM]", f"purpose: {spec.purpose}", f"authority: {spec.authority}", ""]
    if mode == "agent":
        out += [
            "## PRECONDITIONS [NORM]",
            *[f"{line} NOT-MEASURED" for line in spec.preconditions],
            f"rule: {spec.precondition_rule}",
            "",
        ]
    return out


def _contract(header: Dict[str, Any], rules: Ruleset, mode: str) -> List[str]:
    """The contract, every line from the ruleset (the header carries the same
    loop, hold_if, forbid and prove); what differs by mode is its authority,
    its preconditions, its allowed actions and its limits."""
    spec = getattr(rules.modes, mode)
    hold = [f"{rule} -> HOLD the item" for rule in header["hold_if"]] + list(rules.hard_stop)
    limits = (
        ["## LIMITS [FACT]", *[f"- {line}" for line in spec.limits], ""]
        if mode == "auditor"
        else []
    )
    return [
        "## CONTRACT [FORMAT]",
        f"precedence: {rules.precedence}",
        f"tags: {rules.tags}",
        f"empty values: {rules.empty_values}",
        f"self-falsifier: {rules.self_falsifier}",
        f"loop per item: {' -> '.join(header['loop'])}",
        f"VERIFY: {rules.verify_step}",
        f"PROVE: {header['prove']['suggestion']}; expect {header['prove']['expect']}",
        "",
        *_mode_lines(rules, mode),
        "## HARD-STOP [NORM]",
        *[f"HS-{n:02d} {line}" for n, line in enumerate(hold, 1)],
        "",
        "## FORBID [NORM]",
        *[f"- {rule}" for rule in header["forbid"]],
        "",
        "## INVARIANTS [NORM]",
        *[f"- {line}" for line in rules.invariants],
        "",
        "## ALLOWED [NORM]",
        *spec.allowed,
        "",
        *limits,
    ]


def _agent_read(
    text: Optional[str], record: Dict[str, Any], rules: Ruleset, current: str
) -> List[str]:
    """No code for an agent: the span to open in the target and the recheck
    it must pass first (a VOID or MISSING item is HOLD before any read)."""
    if text is None:
        return [f"read [NORM]: HOLD: {current}"]
    start, end, name = _span(text, record["line"])
    rel = _one_line(record["file"])
    return [
        f"span [FACT]: {rel}:{start}-{end}" + (f" `{name}`" if name else ""),
        f"read [NORM]: {rules.modes.agent.read.format(file=rel, span=f'{start}-{end}')}",
    ]


def _family(gid: str, record: Dict[str, Any], count: int) -> List[str]:
    """S2 family header: what its items share, stated once (display only)."""
    return [
        f"### {gid} {record['kind']} {record['rule']} {record['severity'] or 'review'} | items {count}",
        "family [FACT]: same kind, rule, severity, fix, channel and evidence shape: "
        + _one_line(_shape(record["evidence"])),
        f"channel [FACT]: {record['channel_state']}",
        f"fix [DERIVED]: {_one_line(record['fix'])}",
        "",
    ]


def _locator_text(record: Dict[str, Any]) -> str:
    # PROVE compares both keys across a re-scan (ai_report.prove_state)
    return (
        f"{record['locator'] or '(the symbol itself)'} semantic_key={record['semantic_key']} "
        f"cause_key={record['cause_key']}"
    )


def _promise_text(promise: Dict[str, Any]) -> str:
    return (
        f"\"{_one_line(promise['promise'])}\" (docstring line {promise['promise_line']}, "
        f"{promise['claim_kind']}; basis {promise['basis']}"
        + (f": {_one_line(promise['detail'])}" if promise["detail"] else "")
        + ")"
    )


def _member_block(
    n: int,
    record: Dict[str, Any],
    root: Path,
    rules: Ruleset,
    mode: str,
    tier: str = "capped",
    sources: Optional[Dict[str, Tuple[Optional[str], str]]] = None,
    bref: str = "",
) -> List[str]:
    """One item inside its family: everything that is its own (id, location,
    locator, binding, evidence, promise, code); the family states the fix and
    the channel, FILES the scan-time hash."""
    if sources is not None and record["file"] in sources:
        text, sha = sources[record["file"]]
    else:
        text, sha = _source(root, record["file"])
        if sources is not None:
            sources[record["file"]] = (text, sha)
    bound = record["source_sha256"]
    # Code is shown only from the content the scan analyzed. A file that changed
    # after the scan, or a result with no scan-time hash, gets no code and no
    # verdict from this block: it is HOLD until re-scanned.
    if bound == MISSING:
        current, text = "MISSING: no scan-time hash; HOLD, re-scan", None
    elif sha != bound:
        current, text = (
            f"VOID: the file changed after the scan (now {sha[:16]}); HOLD, re-scan",
            None,
        )
    else:
        current = "the file is the content the scan analyzed"
    severity = record["severity"] or "review"
    out = [
        f"#### W{n:02d} {record['id']} {record['kind']} {record['rule']} {severity}",
        f"at [FACT]: {_one_line(record['file'])}:{record['line']}",
        f"locator [FACT]: {_locator_text(record)}",
        f"bound_to [FACT]: {bref} ({current})",
        f"evidence [FACT]: {_one_line(record['evidence'])}",
    ]
    promise = record.get("promise")
    if promise:
        out.append(f"promise [FACT]: {_promise_text(promise)}")
        out.append(f"verify [NORM]: {_claim_question(promise, rules)}")
    if mode == "agent":
        out += _agent_read(text, record, rules, current)
    else:
        out += (
            _code(text, record["line"], record["file"], tier)
            if text is not None
            else ["code [FACT]: NOT-APPLICABLE: HOLD"]
        )
    return out + [""]


def render_ai_report_md(
    result: Any,
    limit: Optional[int] = None,
    mode: str = "auditor",
    token_budget: Optional[int] = None,
) -> str:
    """The work order: every item in priority order; the first `limit` (all
    when None) as full blocks, the rest as one backlog line each. `mode` is
    the reader: auditor (the default: evidence excerpts, read-only) or agent
    (no code copied; it holds until its preconditions pass). Both render the
    same records."""
    if mode not in MODES:
        raise ai_report.AiReportInvalidError(f"unknown work-order mode {mode!r}")
    view = build_report_view(result)
    # through the module, so the work order and the JSON Lines always run the same
    # code; one ruleset read serves the header and every contract line
    rules = ai_report.ruleset()
    records = ai_report.build_records(view, rules=rules)
    ai_report.validate(records)
    header, items = records[0], _grouped(records[1:])
    root = Path(view.target if view.is_project else str(Path(view.target).parent))
    sources: Dict[str, Tuple[Optional[str], str]] = {}
    fixed = (header, view, rules, mode, root, sources)
    if token_budget is None:
        cut = len(items) if limit is None else max(0, limit)
        doc = _document(fixed, items, ["capped"] * cut + [_INDEX] * (len(items) - cut), None)
    elif mode != "auditor":
        raise ai_report.AiReportInvalidError(
            "--ai-token-budget bounds the auditor work order; an agent's is bounded by --ai-limit"
        )
    elif limit is not None:  # FH-S4-F02: neither bound may silently override the other
        raise ai_report.AiReportInvalidError(
            "--ai-limit and --ai-token-budget bound the work order in two different ways; give one"
        )
    else:
        doc = _document(fixed, items, _fit(fixed, items, token_budget), token_budget)
    _check_lossless(doc, items)
    return doc


_INDEX = "index"  # T3: one index line
_TIER_NAME = {"full": "T1", "evidence": "T2", _INDEX: "T3"}


def estimate_tokens(text: str) -> int:
    """Estimated tokens of a text: characters / 4, rounded up. No tokenizer
    is used; the document says so beside the number."""
    return (len(text) + 3) // 4


def _binding(record: Dict[str, Any], fixed) -> str:
    """MATCH when the file is still the content the scan analyzed; VOID (it
    changed or is gone) and MISSING (no scan-time hash) hold the item."""
    root, sources = fixed[4], fixed[5]
    if record["source_sha256"] == MISSING:
        return "MISSING HOLD"
    if record["file"] not in sources:
        sources[record["file"]] = _source(root, record["file"])
    return "MATCH" if sources[record["file"]][1] == record["source_sha256"] else "VOID HOLD"


def _index_line(record: Dict[str, Any], tiered: bool, bref: str) -> str:
    """One line per item not drawn as a block (FH-S4-F01): its file's FILES
    row states the full scan-time hash and whether the file still holds it,
    so an index line never stands for content the scan did not analyze. The
    path comes last (it may hold spaces)."""
    tier = f" channel:{record['channel_state']} tier:3" if tiered else ""
    return (
        f"- {record['id']} {record['severity'] or 'review'} {record['rule']} file:{bref}{tier} "
        f"at:{_one_line(record['file'])}:{record['line']}"
    )


def _files(items: List[Dict[str, Any]], refs: Dict[str, str], fixed) -> List[str]:
    """Every file of the work order once: its scan-time hash and binding."""
    first: Dict[str, Dict[str, Any]] = {}
    for record in items:
        first.setdefault(record["file"], record)
    out = [
        "## FILES [FACT]",
        "bound_to per file: the SHA-256 of the bytes the scan analyzed; binding MATCH, VOID HOLD (the file "
        "changed after the scan) or MISSING HOLD (no scan-time hash); an item names its file's row",
    ]
    for path, ref in refs.items():
        record = first[path]
        out.append(
            f"- {ref} binding:{_binding(record, fixed)} sha256:{record['source_sha256']} file:{_one_line(path)}"
        )
    return out + [""]


def _fit(fixed, items: List[Dict[str, Any]], budget: int) -> List[str]:
    """The deepest tier per item, in priority order, that keeps the whole
    document within `budget`; every item keeps at least its index line."""
    tiers = [_INDEX] * len(items)
    if estimate_tokens(_document(fixed, items, tiers, budget)) > budget:
        _unsatisfiable(fixed, items, budget)
    room = budget * 4 - len(_document(fixed, items, tiers, budget))
    _allocate(fixed, items, tiers, room)
    return _settle(fixed, items, tiers, budget)


def _unsatisfiable(fixed, items: List[Dict[str, Any]], budget: int) -> None:
    """BUDGET_UNSATISFIABLE with the least budget that holds the index. The
    document states its budget, so the floor grows with the budget's digits:
    the least budget that holds itself, not a guess."""
    tiers = [_INDEX] * len(items)
    least = budget
    while estimate_tokens(_document(fixed, items, tiers, least)) > least:
        least = estimate_tokens(_document(fixed, items, tiers, least))
    raise ai_report.AiReportInvalidError(
        f"BUDGET_UNSATISFIABLE: the index of every item needs at least {least} estimated tokens; "
        f"the budget is {budget}"
    )


def _coster(fixed, items: List[Dict[str, Any]]) -> Callable[[int, str], int]:
    """cost(i, tier): the characters a tier adds over item i's index line,
    with its family header when it opens one (items are grouped by family and
    drawn in order, so a family's header appears exactly when its first item
    is drawn)."""
    header, view, rules, mode, root, sources = fixed
    refs = _file_refs(items)
    heads = {
        i for i in range(len(items)) if i == 0 or _family_key(items[i]) != _family_key(items[i - 1])
    }

    def cost(i: int, tier: str) -> int:
        bref = refs[items[i]["file"]]
        block = _member_block(i + 1, items[i], root, rules[0], mode, tier, sources, bref)
        if i in heads:
            block = _family(f"G{len(heads):02d}", items[i], 1) + block
        return len("\n".join(block)) + 1 - (len(_index_line(items[i], True, bref)) + 1)

    return cost


def _allocate(fixed, items: List[Dict[str, Any]], tiers: List[str], room: int) -> None:
    """Evidence first, then whole bodies, into `tiers`, within `room`
    characters over the index."""
    cost = _coster(fixed, items)
    # Breadth first (S4-D1): every item gets its evidence before any item gets
    # more. An item's evidence form is the cheaper of T2 and T1 (FH-S4-D1-01):
    # a short function's whole body costs less than its excerpt with the range
    # to read, and it carries the same evidence. Both passes go in priority
    # order and stop at the first item that does not fit.
    for i in range(len(items)):
        excerpt, whole = cost(i, "evidence"), cost(i, "full")
        tier, need = ("full", whole) if whole <= excerpt else ("evidence", excerpt)
        if need > room:
            break
        tiers[i], room = tier, room - need
    for i in range(len(items)):
        if tiers[i] == _INDEX:
            break
        if tiers[i] == "full":
            continue
        need = cost(i, "full") - cost(i, "evidence")
        if need > room:
            break
        tiers[i], room = "full", room - need


def _settle(fixed, items: List[Dict[str, Any]], tiers: List[str], budget: int) -> List[str]:
    """The rendered document is the check: the allocation's estimate ignores
    small layout effects (block numbers, counts). Breadth first here too: the
    last whole body gives way before any item loses its evidence, so a budget
    that holds every item at its evidence form keeps it; only a whole body
    whose excerpt is cheaper gives way to it (FH-S4-D1-01), any other change
    would not shorten the document."""
    cost = _coster(fixed, items)
    while estimate_tokens(_document(fixed, items, tiers, budget)) > budget:
        whole = [
            i
            for i, tier in enumerate(tiers)
            if tier == "full" and cost(i, "full") > cost(i, "evidence")
        ]
        if whole:
            tiers[whole[-1]] = "evidence"
        else:
            tiers[[i for i, tier in enumerate(tiers) if tier != _INDEX][-1]] = _INDEX
    return tiers


def _document(fixed, items: List[Dict[str, Any]], tiers: List[str], budget: Optional[int]) -> str:
    header, view, rules, mode, root, sources = fixed
    drawn = [(r, t) for r, t in zip(items, tiers) if t != _INDEX]
    listed = [r for r, t in zip(items, tiers) if t == _INDEX]
    score = "NOT-MEASURED" if header["score"] is None else f"{header['score']:.1f}"
    out = [
        "# AI-SLOP WORK ORDER",
        f"format: {FORMAT} | records {header['schema']} | tool {header['tool']} {header['version']} | "
        f"engine {header['engine']}",
        f"target: {_one_line(_target_name(view.target))} | files {header['files']} | score {score} {header['status']} "
        "(pattern channel only)",
        f"items: {len(items)} | work order {len(drawn)} | backlog {len(listed)}",
        *(_one_line(step) for step in view.next_steps if step.startswith(CI_BLOCKERS)),
        f"ruleset: {RULESET_SCHEMA} {rules[0].version} sha256:{rules[1]}",
        f"mode: {mode}",
    ]
    if budget is not None:
        counts = {
            name: sum(1 for t in tiers if _TIER_NAME[t] == name) for name in ("T1", "T2", "T3")
        }
        out.append(
            f"budget: {budget} estimated tokens (characters / 4, not a tokenizer count) | tiers T1 {counts['T1']}, "
            f"T2 {counts['T2']}, T3 {counts['T3']} (T1 whole function, T2 signature, evidence and the range to "
            "read, T3 index line)"
        )
    refs = _file_refs(items)
    out += [
        "",
        *_contract(header, rules[0], mode),
        "## MEASUREMENT [FACT]",
        *_measurement(header, view),
        "",
        *_rules(items, rules[0]),
        *_files(items, refs, fixed),
        "## WORK-ORDER",
        "order: critical, high, review candidates, medium, low; within each, the items of one family "
        "together (same kind, rule, severity, fix, channel and evidence shape)",
        "grouping: display only: every item keeps its own block, its own verdict and its own response line",
        "",
    ]
    n = 0
    for g, (_, family) in enumerate(
        groupby(drawn, key=lambda drawn_item: _family_key(drawn_item[0])), 1
    ):
        members = list(family)
        out += _family(f"G{g:02d}", members[0][0], len(members))
        for record, tier in members:
            n += 1
            out += _member_block(
                n, record, root, rules[0], mode, tier, sources, refs[record["file"]]
            )
    out += [
        "## BACKLOG",
        "same contract; open the file and work the item as a WORK-ORDER block; "
        "its semantic_key and cause_key are in the JSON Lines (--format ai)",
    ]
    if listed:
        out += [_index_line(r, budget is not None, refs[r["file"]]) for r in listed]
    else:
        out.append("NOT-APPLICABLE: every item is in the work order")
    out += [
        "",
        "## RESPONSE-FORM [FORMAT]",
        "one line per item worked, in order, then one summary line:",
        "`<id> ACK|REJECT|HOLD verify=PASS|FAIL fix=<one line|NOT-APPLICABLE: why> "
        "prove=PASS|FAIL|NOT-MEASURED evidence=<file:line or test name>`",
        "`SUMMARY worked=<n> ack=<n> reject=<n> hold=<n> proved=<n> not_worked=<n> "
        "not_checked=<ids with origin NOT_CHECKED|none>`",
        "",
    ]
    return "\n".join(out)


_ROW = re.compile(r"^- (B\d+) binding:(?:MATCH|VOID HOLD|MISSING HOLD) sha256:(\S+) file:(.+)$")
_GROUP = re.compile(r"^### G\d+ .* \| items (\d+)$")
_MEMBER = re.compile(r"^#### W\d+ ([FC][0-9a-f]{12}) (\S+) (\S+) (\S+)$")
_INDEXED = re.compile(
    r"^- ([FC][0-9a-f]{12}) (\S+) (\S+) file:(B\d+)(?: channel:\S+ tier:3)? at:(.+)$"
)


def _field(lines: List[str], start: int, tag: str) -> Optional[str]:
    """The value of `tag` in the block that starts at `start` (up to its blank line)."""
    for line in lines[start + 1 :]:
        if not line:
            return None
        if line.startswith(tag):
            return line[len(tag) :]
    return None


def _read_item(
    lines: List[str],
    k: int,
    found: "re.Match[str]",
    is_member: bool,
    fix: Optional[str],
    channel: Optional[str],
) -> Tuple[str, Tuple[Optional[str], ...]]:
    """(file reference, the fields the document shows) for the item line at k:
    a member's kind, rule, severity, location, locator and semantic key,
    evidence, promise and its family's fix and channel; an index line's
    severity, rule and location."""
    if is_member:
        bref = (_field(lines, k, "bound_to [FACT]: ") or "").split(" ", 1)[0]
        return bref, (
            found.group(2),
            found.group(3),
            found.group(4),
            _field(lines, k, "at [FACT]: "),
            _field(lines, k, "locator [FACT]: "),
            _field(lines, k, "evidence [FACT]: "),
            _field(lines, k, "promise [FACT]: "),
            fix,
            channel,
        )
    return found.group(4), (found.group(2), found.group(3), found.group(5))


def _own(record: Dict[str, Any], is_member: bool) -> Tuple[Optional[str], ...]:
    """The same fields from the item's record (FH-S2-01: every field an item
    block or an index line shows)."""
    where = f"{_one_line(record['file'])}:{record['line']}"
    severity = record["severity"] or "review"
    if is_member:
        promise = record.get("promise")
        return (
            record["kind"],
            record["rule"],
            severity,
            where,
            _locator_text(record),
            _one_line(record["evidence"]),
            _promise_text(promise) if promise else None,
            _one_line(record["fix"]),
            record["channel_state"],
        )
    return (severity, record["rule"], where)


def _item_problems(
    record: Optional[Dict[str, Any]],
    rid: str,
    bref: str,
    shown: Tuple[Optional[str], ...],
    files: Dict[str, Tuple[str, str]],
    is_member: bool,
) -> List[str]:
    """What is wrong with one item line: not an item, not its record's fields,
    or not bound to its file's scan-time hash."""
    if record is None:
        return [f"{rid} is not an item"]
    problems = []
    if shown != _own(record, is_member):
        problems.append(f"{rid} does not read as its record")
    if files.get(bref) != (_one_line(record["file"]), record["source_sha256"]):
        problems.append(f"{rid} is not bound to its file's scan-time hash")
    return problems


def _check_lossless(doc: str, items: List[Dict[str, Any]]) -> None:
    """S2/S5: the rendered document read back. Every item appears exactly
    once, at its own file and line, with its own evidence, bound to its file's
    scan-time hash, under a family whose fix and channel are its own; the
    family counts add up. Anything else is refused: nothing is written."""
    by_id = {r["id"]: r for r in items}
    lines = doc.split("\n")
    files = {m.group(1): (m.group(3), m.group(2)) for m in map(_ROW.match, lines) if m}
    seen: List[str] = []
    problems: List[str] = []
    counted = members = 0
    fix = channel = None
    for k, line in enumerate(lines):
        group = _GROUP.match(line)
        if group:
            counted += int(group.group(1))
            fix, channel = _field(lines, k, "fix [DERIVED]: "), _field(lines, k, "channel [FACT]: ")
            continue
        member = _MEMBER.match(line)
        found = member or _INDEXED.match(line)
        if found is None:
            continue
        seen.append(found.group(1))
        members += member is not None
        bref, shown = _read_item(lines, k, found, member is not None, fix, channel)
        problems += _item_problems(
            by_id.get(found.group(1)), found.group(1), bref, shown, files, member is not None
        )
    if sorted(seen) != sorted(by_id):
        problems.append(f"{len(seen)} item lines for {len(by_id)} items")
    if counted != members:
        problems.append(f"families count {counted} items, {members} drawn")
    if problems:
        raise ai_report.AiReportInvalidError(
            "the work order is not lossless: " + "; ".join(problems[:5]) + "; nothing was written"
        )
