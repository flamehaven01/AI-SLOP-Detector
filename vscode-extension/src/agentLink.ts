/** The link between the editor and an AI agent working on the backend's fix loop
 *  (backend 3.19.0): the MCP server an agent calls, and the task a person hands
 *  it. Nothing here judges code or edits it: the backend measures, the agent
 *  fixes, a person decides. No `vscode` import, so the rules are tested in node. */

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

/** One server per workspace folder: each stays inside its own folder (the
 *  server refuses any path outside `--root`). */
export function mcpServerSpecs(folders: string[], python: string): McpServerSpec[] {
    return folders.map((root) => ({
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
export function agentTask(item: string, configPath: string): string {
    const lines = [
        item.trimEnd(),
        '',
        '---',
        'How to fix this item (the detector does not edit code):',
        '1. Call slop_work_order on the project (or run `slop-detector --project . --format ai-md`) and find this item there.',
        '2. Call slop_snapshot before any edit (CLI: `slop-detector snapshot . -o before.json`).',
        '3. Verify the item; record ACK, REJECT or UNSURE with the id from the project snapshot, not the id above.',
        '4. Fix the ACKed item and run the project\'s tests.',
        '5. Call slop_prove with the snapshot (CLI: `slop-detector prove . --before before.json`). REVIEWABLE is for a person to review, not an approval.',
    ];
    if (configPath) {
        lines.push(`Note: the editor scans with ${configPath}; slop_snapshot and slop_prove read the project's own .slopconfig.yaml, so their findings can differ.`);
    }
    return lines.join('\n') + '\n';
}

function isObject(value: unknown): boolean {
    return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function baseName(p: string): string {
    const parts = p.split(/[\\/]/).filter((s) => s.length > 0);
    return parts.length > 0 ? parts[parts.length - 1] : p;
}
