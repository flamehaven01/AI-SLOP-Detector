/** The link between the editor and an AI agent working on the backend's fix loop
 *  (backend 3.19.0): the MCP server an agent calls, and the task a person hands
 *  it. Nothing here judges code or edits it: the backend measures, the agent
 *  fixes, a person decides. No `vscode` import, so the rules are tested in node. */

import * as path from 'path';
import { isInside } from './backendText';

export const MCP_PROVIDER_ID = 'ai-slop-detector';
const SERVER_KEY = 'ai-slop-detector';

export interface McpServerSpec {
    label: string;
    command: string;
    args: string[];
    root: string;
}

/** The backend's MCP server as `<python> -m slop_detector.cli mcp --root <folder>`. */
export function serverArgs(root: string): string[] {
    return ['-m', 'slop_detector.cli', 'mcp', '--root', root];
}

/** One server per workspace folder, run by that folder's interpreter
 *  (slopDetector.pythonPath per folder); each stays inside its own folder (the
 *  server refuses any path outside `--root`). */
export function mcpServerSpecs(folders: { root: string; python: string }[]): McpServerSpec[] {
    return folders.map(({ root, python }) => ({
        label: folders.length > 1 ? `AI-SLOP Detector (${baseName(root)})` : 'AI-SLOP Detector',
        command: python,
        args: serverArgs(root),
        root,
    }));
}

/** Registers the provider through `vscode.lm` when this VS Code has the MCP API
 *  (1.101+); older editors and forks without it keep every other feature. */
export function registerMcpProvider(
    lm: any, definitions: () => unknown[], onDidChange?: unknown,
): { dispose(): void } | undefined {
    if (!lm || typeof lm.registerMcpServerDefinitionProvider !== 'function') { return undefined; }
    return lm.registerMcpServerDefinitionProvider(MCP_PROVIDER_ID, {
        onDidChangeMcpServerDefinitions: onDidChange,
        provideMcpServerDefinitions: () => definitions(),
    });
}

export type McpJsonResult =
    | { outcome: 'written'; text: string }
    | { outcome: 'present' }
    | { outcome: 'invalid' };

/** `.mcp.json` for Claude Code with this server added. Other servers are kept;
 *  an existing entry of this name is never replaced; a file that is not a JSON
 *  object is left alone. */
export function mergeMcpJson(existing: string | undefined, python: string, root: string): McpJsonResult {
    let config: any = {};
    if (existing !== undefined && existing.trim() !== '') {
        try { config = JSON.parse(existing); } catch { return { outcome: 'invalid' }; }
        if (!isObject(config) || (config.mcpServers !== undefined && !isObject(config.mcpServers))) {
            return { outcome: 'invalid' };
        }
    }
    const servers = { ...(config.mcpServers ?? {}) };
    if (SERVER_KEY in servers) { return { outcome: 'present' }; }
    servers[SERVER_KEY] = { command: python, args: serverArgs(root) };
    return { outcome: 'written', text: JSON.stringify({ ...config, mcpServers: servers }, null, 2) + '\n' };
}

/** The task "Fix with Agent" copies: the work order item, then how the fix is
 *  proved. The item comes from a scan of its file alone, so its id differs from
 *  the project snapshot's; VERIFY takes the project's ids. */
export function agentTask(item: string, configPath: string, version = ''): string {
    const lines = [
        item.trimEnd(),
        '',
        '---',
        'How to fix this item (the detector does not edit code):',
        '1. Call slop_work_order on the project with mode "agent" (CLI: `slop-detector --project . --format ai-md --ai-mode agent`) and find this item there.',
        '2. Call slop_snapshot before any edit (CLI: `slop-detector snapshot . -o before.json`).',
        '3. Verify the item and write the decision to verify.json: {"schema": "ai-slop-verify-record/1", "before_snapshot_sha256": "<self_digest of before.json>", "decisions": [{"id": "<id from the project snapshot, not the id above>", "decision": "ACK | REJECT | UNSURE", "reason": "..."}]}.',
        '4. Fix the ACKed item. Run the project\'s tests only under an approved test profile; otherwise report the tests as NOT_MEASURED.',
        '5. Call slop_prove with the snapshot and decisions "verify.json" (CLI: `slop-detector prove . --before before.json --decisions verify.json`). REVIEWABLE is for a person to review, not an approval.',
    ];
    const config = configPath || "the project's .slopconfig.yaml, if it has one";
    if (atLeast(version, 3, 20)) {
        // 3.20 snapshot and prove take config_path; MCP work orders never look for the
        // project's file, snapshot and prove do: one explicit file keeps the three alike.
        lines.push(`Config: pass ${config} as config_path to slop_work_order, slop_snapshot and slop_prove (CLI: --config), so all three use one config; SLOP_CONFIG wins over it.`);
        lines.push(`This work order came from backend ${version}; if your MCP server runs another backend, check that it accepts config_path and whether its SLOP_CONFIG differs, or the three may not be measured alike.`);
    } else if (configPath) {
        lines.push(`Note: the editor scans with ${configPath}; slop_snapshot and slop_prove read the project's own .slopconfig.yaml, so their findings can differ.`);
    }
    return lines.join('\n') + '\n';
}

/** The config file the work order's scan read, as an absolute path: the CLI ran in
 *  `cwd`, so a relative setting names a file there, not under an MCP server's root. */
export function configUsed(configPath: string, cwd: string): string {
    return configPath ? path.resolve(cwd, configPath) : '';
}

/** The backend version a work order names in its header (`| tool <name> X.Y.Z |`),
 *  or '' when it names none. */
export function workOrderVersion(text: string): string {
    const m = /\| tool \S+ (\d+\.\d+\.\d+)/.exec(text);
    return m ? m[1] : '';
}

function atLeast(version: string, major: number, minor: number): boolean {
    const m = /^(\d+)\.(\d+)/.exec(version);
    return !!m && (Number(m[1]) > major || (Number(m[1]) === major && Number(m[2]) >= minor));
}

function isObject(value: unknown): boolean {
    return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function baseName(p: string): string {
    const parts = p.split(/[\\/]/).filter((s) => s.length > 0);
    return parts.length > 0 ? parts[parts.length - 1] : p;
}

export interface FileIo {
    exists(p: string): boolean;
    read(p: string): string;
    realpath(p: string): string;
    write(p: string, text: string): void;
}

/** Writes `text` to `file` only when the file is still what was read before the
 *  person confirmed (`expected`, undefined = no file), and only when it (links
 *  resolved) is inside `folder`: a change made meanwhile is kept, not overwritten. */
export function writeIfUnchanged(
    file: string, folder: string, expected: string | undefined, text: string, io: FileIo,
): 'written' | 'changed' | 'outside' {
    const exists = io.exists(file);
    if (exists && !isInside(io.realpath(file), io.realpath(folder))) { return 'outside'; }
    const current = exists ? io.read(file) : undefined;
    if (current !== expected) { return 'changed'; }
    io.write(file, text);
    return 'written';
}
