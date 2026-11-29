import * as fs from 'fs';
import * as path from 'path';
import * as vscode from 'vscode';
import { mcpServerSpecs, mergeMcpJson, registerMcpProvider, writeIfUnchanged } from './agentLink';

/** The interpreter the extension runs the backend with, for one folder
 *  (slopDetector.pythonPath can differ per folder of a multi-root workspace). */
function python(folder?: vscode.Uri): string {
    return vscode.workspace.getConfiguration('slopDetector', folder).get<string>('pythonPath', 'python') || 'python';
}

function folders(): { root: string; python: string }[] {
    return (vscode.workspace.workspaceFolders ?? []).map((f) => ({ root: f.uri.fsPath, python: python(f.uri) }));
}

/** Offers the backend's MCP server (`[mcp]` extra, Python 3.10+) to agents in this
 *  VS Code, one per workspace folder, where the editor has the MCP API (1.101+).
 *  Starting it and using its tools stay under the editor's own approval. */
export function registerMcpServers(context: vscode.ExtensionContext): void {
    const changed = new vscode.EventEmitter<void>();
    const version = String(context.extension?.packageJSON?.version ?? '');
    const definitions = () => mcpServerSpecs(folders()).map((spec) => {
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

const fileIo = {
    exists: (p: string) => fs.existsSync(p),
    read: (p: string) => fs.readFileSync(p, 'utf-8'),
    realpath: (p: string) => fs.realpathSync(p),
    write: (p: string, text: string) => fs.writeFileSync(p, text, 'utf-8'),
};

/** Command: add this server to a folder's `.mcp.json` (read by Claude Code), only
 *  when asked, next to the servers already there and never over an entry of
 *  the same name; written only if the file did not change while you decided. */
export async function writeMcpJson(): Promise<void> {
    const folder = (vscode.workspace.workspaceFolders?.length ?? 0) > 1
        ? await vscode.window.showWorkspaceFolderPick({ placeHolder: 'Folder whose .mcp.json gets the server' })
        : vscode.workspace.workspaceFolders?.[0];
    if (!folder) { return; }
    const file = path.join(folder.uri.fsPath, '.mcp.json');
    const existing = fs.existsSync(file) ? fs.readFileSync(file, 'utf-8') : undefined;
    const result = mergeMcpJson(existing, python(folder.uri), folder.uri.fsPath);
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
    const outcome = writeIfUnchanged(file, folder.uri.fsPath, existing, result.text, fileIo);
    if (outcome === 'changed') {
        vscode.window.showWarningMessage('[!] .mcp.json changed while you decided; it was left as it is. Run the command again.');
    } else if (outcome === 'outside') {
        vscode.window.showWarningMessage('[!] .mcp.json links outside the workspace folder; it was left as it is.');
    } else {
        vscode.window.showInformationMessage('[+] .mcp.json updated: Claude Code asks you to approve the server on its next start.');
    }
}
