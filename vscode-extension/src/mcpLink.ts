import * as fs from 'fs';
import * as path from 'path';
import * as vscode from 'vscode';
import { mcpServerSpecs, mergeMcpJson, registerMcpProvider } from './agentLink';

/** The interpreter the extension already runs the backend with. */
function python(): string {
    return vscode.workspace.getConfiguration('slopDetector').get<string>('pythonPath', 'python') || 'python';
}

function folders(): string[] {
    return (vscode.workspace.workspaceFolders ?? []).map((f) => f.uri.fsPath);
}

/** Offers the backend's MCP server (`[mcp]` extra, Python 3.10+) to agents in this
 *  VS Code, one per workspace folder, where the editor has the MCP API (1.101+).
 *  Starting it and using its tools stay under the editor's own approval. */
export function registerMcpServers(context: vscode.ExtensionContext): void {
    const changed = new vscode.EventEmitter<void>();
    const version = String(context.extension?.packageJSON?.version ?? '');
    const definitions = () => mcpServerSpecs(folders(), python()).map((spec) => {
        const definition = new (vscode as any).McpStdioServerDefinition(spec.label, spec.command, spec.args, {}, version);
        definition.cwd = vscode.Uri.file(spec.root);
        return definition;
    });
    const registration = registerMcpProvider((vscode as any).lm, definitions, changed.event);
    if (!registration) { changed.dispose(); return; }
    context.subscriptions.push(
        registration,
        changed,
        vscode.workspace.onDidChangeWorkspaceFolders(() => changed.fire()),
        vscode.workspace.onDidChangeConfiguration((e) => {
            if (e.affectsConfiguration('slopDetector.pythonPath')) { changed.fire(); }
        }),
    );
}

/** Command: add this server to a folder's `.mcp.json` (read by Claude Code), only
 *  when asked, next to the servers already there and never over an entry of
 *  the same name. */
export async function writeMcpJson(): Promise<void> {
    const folder = (vscode.workspace.workspaceFolders?.length ?? 0) > 1
        ? await vscode.window.showWorkspaceFolderPick({ placeHolder: 'Folder whose .mcp.json gets the server' })
        : vscode.workspace.workspaceFolders?.[0];
    if (!folder) { return; }
    const file = path.join(folder.uri.fsPath, '.mcp.json');
    const existing = fs.existsSync(file) ? fs.readFileSync(file, 'utf-8') : undefined;
    const result = mergeMcpJson(existing, python(), folder.uri.fsPath);
    if (result.outcome === 'present') {
        vscode.window.showInformationMessage('[=] .mcp.json already has an "ai-slop-detector" server; it was left as it is.');
        return;
    }
    if (result.outcome === 'invalid') {
        vscode.window.showWarningMessage('[!] .mcp.json is not a JSON object with "mcpServers"; it was left as it is.');
        return;
    }
    const answer = await vscode.window.showInformationMessage(
        `Add the AI-SLOP Detector MCP server to ${file}? Other servers in it stay. `
        + 'It runs the backend with the [mcp] extra on Python 3.10+.',
        { modal: true }, 'Add',
    );
    if (answer !== 'Add') { return; }
    fs.writeFileSync(file, result.text, 'utf-8');
    vscode.window.showInformationMessage('[+] .mcp.json updated: Claude Code asks you to approve the server on its next start.');
}
