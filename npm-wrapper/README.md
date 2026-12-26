# ai-slop-detector

Finds code that looks finished but is not, hands it to you or your coding
agent, and checks that the warning was not just hidden.

This is the Node launcher of the `AI-SLOP-DETECTOR` Python CLI.

This package does **not** reimplement analysis logic in Node. It forwards all
arguments to the Python backend and preserves:

- command semantics
- stdout / stderr
- exit codes

## Install

```bash
npm install --save-dev ai-slop-detector
# or:
# pnpm add -D ai-slop-detector
# yarn add -D ai-slop-detector
# bun add -d ai-slop-detector
```

## Python Backend Requirement

The npm wrapper needs a Python backend to execute.

Supported backend discovery order:

1. `AI_SLOP_DETECTOR_EXECUTABLE`
2. active `VIRTUAL_ENV` scripts
3. `ai-slop-detector` / `slop-detector` on `PATH`
4. `python -m slop_detector.cli`
5. `python3 -m slop_detector.cli`
6. `py -m slop_detector.cli` on Windows
7. `uvx --from ai-slop-detector==<this package's version> slop-detector`
8. `pipx run --spec ai-slop-detector==<this package's version> slop-detector`

With nothing installed, steps 7-8 run the PyPI release of the same version as
this npm package, fetched by uv (which can also fetch Python) or pipx. An
installed backend from steps 1-6 is used as it is, whatever its version.

Recommended Python install:

```bash
pip install ai-slop-detector
```

## Usage

```bash
npx ai-slop-detector scan .
npx ai-slop-detector review . --format json
npx ai-slop-detector pulse . --format json
npx ai-slop-detector sweep dead-code . --format json
```

`npx ai-slop-detector mcp` starts the MCP stdio server of the Python CLI it runs. The
server is on the official MCP SDK and needs the `[mcp]` extra on Python 3.10+; without
it the command exits with an error. Every path a tool reads or writes stays inside
`--root` (default: the working directory).

## Typed Output Contract

The wrapper also ships version-pinned TypeScript interfaces for the structured
CLI outputs:

```ts
import type { ScanOutput, ReviewOutput, HealthOutput, SweepOutput } from "ai-slop-detector/types";
```

These types mirror the current JSON contracts for:

- `scan`
- `review`
- `pulse`
- `sweep`
- `explain`

## Programmatic Node API

The package root exports a thin async API over the same backend:

```ts
import {
  computeHealth,
  reviewChanges,
  runCleanupFamily,
  scanProject,
} from "ai-slop-detector";

const scan = await scanProject(process.cwd());
const review = await reviewChanges(process.cwd());
const health = await computeHealth(process.cwd());
const cleanup = await runCleanupFamily("dead-code", process.cwd());
```

## Notes

- `--format json` and `--json` are equivalent structured-output surfaces.
- The wrapper is intentionally thin so Node-first teams can adopt the CLI
  without changing product semantics.
