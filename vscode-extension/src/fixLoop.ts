import * as fs from 'fs';
import * as vscode from 'vscode';
import { escapeHtml } from './webviewUtil';

/** Read-only Fix Loop view: the receipt of `prove`, bound to the snapshot and the
 *  verify record the user picks. Nothing is edited, run, approved or stored: the
 *  view reads three existing files and shows what they say. */

export const RECEIPT_SCHEMA = 'ai-slop-prove-receipt/1';
export const SNAPSHOT_SCHEMA = 'ai-slop-proof-snapshot/1';
export const VERIFY_SCHEMA = 'ai-slop-verify-record/1';

type Json = Record<string, any>;

export interface Binding { name: string; state: 'bound' | 'mismatch' | 'not given'; detail: string }

export interface FixLoopModel {
    acceptance: string;
    meaning: string;
    reasons: string[];
    bindings: Binding[];
    changedIds: string[] | undefined;  // undefined: a receipt from a backend before 3.20
    counts: Record<string, number>;
    newFindings: number;
    measurementChanges: string[];
    items: Json[];
    tests: string;
}

/** The model of the view; an Error names the file that is not what it claims. */
export function fixLoopModel(receipt: Json, snapshot?: Json, verify?: Json): FixLoopModel {
    if (receipt?.schema !== RECEIPT_SCHEMA) { throw new Error(`the receipt is not ${RECEIPT_SCHEMA}`); }
    if (snapshot && snapshot.schema !== SNAPSHOT_SCHEMA) { throw new Error(`the snapshot is not ${SNAPSHOT_SCHEMA}`); }
    if (verify && verify.schema !== VERIFY_SCHEMA) { throw new Error(`the verify record is not ${VERIFY_SCHEMA}`); }
    const before = String(receipt.before_sha256 || '');
    const bind = (name: string, given: Json | undefined, digest: string): Binding => {
        if (!given) { return { name, state: 'not given', detail: '' }; }
        return digest === before
            ? { name, state: 'bound', detail: `before ${before.slice(0, 12)}` }
            : { name, state: 'mismatch', detail: `${digest.slice(0, 12)} is not the receipt's snapshot ${before.slice(0, 12)}` };
    };
    const items: Json[] = Array.isArray(receipt.items) ? receipt.items : [];
    const changed = receipt.changed;
    const newItems: Json[] = Array.isArray(receipt.new_items) ? receipt.new_items : [];
    const acceptance = String(receipt.acceptance);
    return {
        acceptance,
        meaning: acceptance === 'REVIEWABLE'
            ? 'a candidate for a person to review, not an approval'
            : 'held: see the reasons',
        reasons: receipt.reasons || [],
        bindings: [
            bind('snapshot', snapshot, String(snapshot?.self_digest || '')),
            bind('verify record', verify, String(verify?.before_snapshot_sha256 || '')),
        ],
        changedIds: changed ? changed.ids : undefined,
        counts: changed ? changed.counts : {},
        newFindings: changed ? changed.new_findings : newItems.reduce((n, i) => n + (i.count || 0), 0),
        measurementChanges: receipt.measurement_changes || [],
        items,
        tests: String(receipt.tests || 'NOT_MEASURED'),
    };
}

function rows(items: Json[]): string {
    return items.map((i) => `<tr><td><code>${escapeHtml(String(i.id))}</code></td><td>${escapeHtml(String(i.state))}</td>`
        + `<td>${escapeHtml(String(i.reason))}</td><td>${escapeHtml(String(i.rule))}</td><td>${escapeHtml(String(i.file))}</td>`
        + `<td>${escapeHtml(String(i.symbol ?? ''))}</td></tr>`).join('');
}

const HEAD = '<tr><th>id</th><th>state</th><th>reason</th><th>rule</th><th>file</th><th>symbol</th></tr>';

export function renderFixLoop(m: FixLoopModel): string {
    const byId = new Map(m.items.map((i) => [i.id, i]));
    const changed = m.changedIds === undefined
        ? '<p>This receipt has no changed-item summary (backend before 3.20): see all items.</p>'
        : `<p>changed items: ${m.changedIds.length} of ${m.items.length} (${escapeHtml(Object.entries(m.counts).map(([s, n]) => `${s} ${n}`).join(', '))}); new findings: ${m.newFindings}</p>`
          + `<table>${HEAD}${rows(m.changedIds.map((id) => byId.get(id)).filter((i): i is Json => !!i))}</table>`;
    const binds = m.bindings.map((b) => `<li>${escapeHtml(b.name)}: <b>${b.state}</b> ${escapeHtml(b.detail)}</li>`).join('');
    const measured = m.measurementChanges.length
        ? `<p><b>measurement changed:</b> ${escapeHtml(m.measurementChanges.join(', '))}; the before and after were not measured alike.</p>` : '';
    return '<!DOCTYPE html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\';">'
        + '<style>body{font-family:var(--vscode-font-family);color:var(--vscode-foreground)}table{border-collapse:collapse}td,th{border:1px solid var(--vscode-panel-border);padding:2px 6px;text-align:left}</style></head><body>'
        + `<h2>Prove receipt: ${escapeHtml(m.acceptance)}</h2><p>${escapeHtml(m.meaning)}. No approval is granted by this view.</p>`
        + `<p>reasons: ${escapeHtml(m.reasons.join(', ') || 'none')}</p><ul>${binds}</ul>${measured}${changed}`
        + `<h3>all items</h3><table>${HEAD}${rows(m.items)}</table><p>tests: ${escapeHtml(m.tests)}</p></body></html>`;
}

let panel: vscode.WebviewPanel | undefined;

async function pick(title: string, required: boolean): Promise<Json | undefined | null> {
    const uris = await vscode.window.showOpenDialog({ title, canSelectMany: false, filters: { JSON: ['json'] } });
    if (!uris || uris.length === 0) { return required ? null : undefined; }
    if (!vscode.workspace.getWorkspaceFolder(uris[0])) { throw new Error(`${uris[0].fsPath} is outside the workspace`); }
    return JSON.parse(fs.readFileSync(uris[0].fsPath, 'utf-8'));
}

/** Command: pick a receipt, then (optional) its snapshot and verify record; show them. */
export async function showFixLoop(): Promise<void> {
    try {
        const receipt = await pick('Fix Loop: the prove receipt (JSON)', true);
        if (receipt === null || receipt === undefined) { return; }
        const snapshot = await pick('Fix Loop: its snapshot (cancel to skip)', false) ?? undefined;
        const verify = await pick('Fix Loop: its verify record (cancel to skip)', false) ?? undefined;
        const html = renderFixLoop(fixLoopModel(receipt, snapshot, verify));
        if (!panel) {
            panel = vscode.window.createWebviewPanel('slopFixLoop', 'Fix Loop', vscode.ViewColumn.Beside, { enableScripts: false });
            panel.onDidDispose(() => { panel = undefined; });
        }
        panel.webview.html = html;
    } catch (error) {
        vscode.window.showErrorMessage(`Fix Loop not shown: ${error instanceof Error ? error.message : String(error)}`);
    }
}
