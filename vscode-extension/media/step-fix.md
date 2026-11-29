### Patch the findings

The detector does not edit code. A person or an AI agent fixes; the backend
measures before and after; a person decides.

- **Fix with Agent — Copy task** (in the hover) copies the item with its
  evidence and the fix loop: `slop_snapshot` before any edit, the decision in
  `verify.json`, fix, then `slop_prove` with those decisions. It edits
  nothing. VERIFY uses the ids of the project snapshot.
- **MCP**: on VS Code 1.101+ the extension offers the backend's MCP server
  (`pip install 'ai-slop-detector[mcp]'`, Python 3.10+) to agents in the
  editor; for Claude Code run **Set Up MCP for Claude Code (.mcp.json)**.
- **QuickFix lightbulb** on `phantom_import`: adding a module to the allowlist
  or a file to `ignore` hides findings; it is not a fix.
- **Auto-Fix Detected Issues** is deprecated: its line edits are not verified.

[Set Up MCP for Claude Code](command:slop-detector.writeMcpJson)

A `REVIEWABLE` receipt from `prove` is a candidate for a person to review, not
an approval. Cleanup advice carries a confidence and an evidence trail: read
the evidence before removing anything flagged `needs` or `unsafe`.
