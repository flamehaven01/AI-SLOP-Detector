import * as fs from 'fs';
import * as vscode from 'vscode';
import { isInside } from './backendText';
import { escapeHtml } from './webviewUtil';

/** Read-only Fix Loop view: the receipt of `prove`, beside the snapshot and the
 *  verify record the user picks. Nothing is edited, run, approved or stored: the
 *  view reads existing files and shows what they declare. It does not re-hash a
 *  snapshot, so a matching digest is a reference match, not proof of integrity. */

export const RECEIPT_SCHEMA = 'ai-slop-prove-receipt/1';
// /2 since backend 3.25; the view reads only the digest, which both have.
export const SNAPSHOT_SCHEMAS = ['ai-slop-proof-snapshot/2', 'ai-slop-proof-snapshot/1'];
export const VERIFY_SCHEMA = 'ai-slop-verify-record/1';
const DIGEST = /^[0-9a-f]{64}$/;
const REFERENCE_NOTE = 'A reference match means the declared snapshot digest matches the receipt; '
    + 'it does not prove the file is authentic or that this verify record is the one prove used.';

type Json = Record<string, any>;

export interface Binding { name: string; state: 'reference match' | 'mismatch' | 'invalid' | 'not given'; detail: string }

export interface FixLoopModel {
    acceptance: string;
    meaning: string;
    reasons: string[];
    bindings: Binding[];
    origins: { CONFIRMED: number; NOT_CHECKED: number } | undefined;  // undefined: a receipt before 3.25
    changedIds: string[] | undefined;  // undefined: a receipt from a backend before 3.20
    counts: Record<string, number>;
    newFindings: number;
    newItems: Json[];
    measurementChanges: string[];
    held: Record<string, string[]>;
    rejected: string[];
    meanings: Record<string, string>;
    limits: string[];
    items: Json[];
    tests: string;
}

const isStr = (v: unknown): v is string => typeof v === 'string';
const isCount = (v: unknown): v is number => Number.isInteger(v) && (v as number) >= 0;
const strList = (v: unknown): v is string[] => Array.isArray(v) && v.every(isStr);
const strMap = (v: unknown, ok: (x: unknown) => boolean): boolean =>
    typeof v === 'object' && v !== null && !Array.isArray(v) && Object.values(v).every(ok);

/** Why the receipt cannot be shown, or '' when its fields have the types the view reads. */
function receiptProblem(r: Json): string {
    if (r?.schema !== RECEIPT_SCHEMA) { return `the receipt is not ${RECEIPT_SCHEMA}`; }
    if (r.acceptance !== 'REVIEWABLE' && r.acceptance !== 'HOLD') { return 'acceptance is neither REVIEWABLE nor HOLD'; }
    if (!isStr(r.before_sha256) || !DIGEST.test(r.before_sha256)) { return 'before_sha256 is not a SHA-256 digest'; }
    if (!strList(r.reasons)) { return 'reasons is not a list of strings'; }
    const advice = (c: any) => c === undefined || (c && isStr(c.state) && isStr(c.reason));
    const item = (i: any) => i && ['id', 'state', 'reason', 'rule', 'file'].every((k) => isStr(i[k])) && advice(i.comparison)
        && (i.origin === undefined || isStr(i.origin));
    if (!Array.isArray(r.items) || !r.items.every(item)) { return 'items are not well formed'; }
    const added = (n: any) => n && isStr(n.rule) && isStr(n.file) && isCount(n.count) && n.count > 0;
    if (!Array.isArray(r.new_items) || !r.new_items.every(added)) { return 'new_items are not well formed'; }
    if (!strList(r.measurement_changes)) { return 'measurement_changes is not a list of strings'; }
    if (r.origins !== undefined && !(isCount(r.origins?.CONFIRMED) && isCount(r.origins?.NOT_CHECKED))) {
        return 'origins is not well formed';
    }
    const c = r.changed;
    if (c !== undefined && !(c && strList(c.ids) && strMap(c.counts, isCount) && isCount(c.new_findings))) {
        return 'changed is not well formed';
    }
    if (r.held_by_decision !== undefined && !strMap(r.held_by_decision, strList)) { return 'held_by_decision is not well formed'; }
    if (r.rejected !== undefined && !strList(r.rejected)) { return 'rejected is not a list of strings'; }
    if (r.reason_meanings !== undefined && !strMap(r.reason_meanings, isStr)) { return 'reason_meanings is not well formed'; }
    if (r.limits !== undefined && !strList(r.limits)) { return 'limits is not a list of strings'; }
    return '';
}

/** The model of the view; an Error says which file is not what it claims. */
export function fixLoopModel(receipt: Json, snapshot?: Json, verify?: Json): FixLoopModel {
    const problem = receiptProblem(receipt);
    if (problem) { throw new Error(problem); }
    if (snapshot && !SNAPSHOT_SCHEMAS.includes(snapshot.schema)) { throw new Error(`the snapshot is not ${SNAPSHOT_SCHEMAS.join(' or ')}`); }
    if (verify && verify.schema !== VERIFY_SCHEMA) { throw new Error(`the verify record is not ${VERIFY_SCHEMA}`); }
    const before: string = receipt.before_sha256;
    const bind = (name: string, given: Json | undefined, digest: unknown): Binding => {
        if (!given) { return { name, state: 'not given', detail: '' }; }
        if (!isStr(digest) || !DIGEST.test(digest)) { return { name, state: 'invalid', detail: 'it declares no SHA-256 snapshot digest' }; }
        return digest === before
            ? { name, state: 'reference match', detail: `declares snapshot ${before.slice(0, 12)}` }
            : { name, state: 'mismatch', detail: `declares snapshot ${digest.slice(0, 12)}, the receipt ${before.slice(0, 12)}` };
    };
    const changed = receipt.changed;
    const newItems: Json[] = receipt.new_items;
    return {
        acceptance: receipt.acceptance,
        meaning: receipt.acceptance === 'REVIEWABLE'
            ? 'a candidate for a person to review, not an approval'
            : 'held: see the reasons',
        reasons: receipt.reasons,
        bindings: [
            bind('snapshot', snapshot, snapshot?.self_digest),
            bind('verify record', verify, verify?.before_snapshot_sha256),
        ],
        origins: receipt.origins,
        changedIds: changed ? changed.ids : undefined,
        counts: changed ? changed.counts : {},
        newFindings: changed ? changed.new_findings : newItems.reduce((n, i) => n + i.count, 0),
        newItems,
        measurementChanges: receipt.measurement_changes,
        held: receipt.held_by_decision || {},
        rejected: receipt.rejected || [],
        meanings: receipt.reason_meanings || {},
        limits: receipt.limits || [],
        items: receipt.items,
        tests: isStr(receipt.tests) ? receipt.tests : 'NOT_MEASURED',
    };
}

const e = (v: unknown) => escapeHtml(String(v ?? ''));
const HEAD = '<tr><th>id</th><th>state</th><th>reason</th><th>rule</th><th>file</th><th>symbol</th></tr>';

function rows(items: Json[]): string {
    return items.map((i) => `<tr><td><code>${e(i.id)}</code></td><td>${e(i.state)}</td><td>${e(i.reason)}${i.origin ? ` (origin: ${e(i.origin)})` : ''}</td>`
        + `<td>${e(i.rule)}</td><td>${e(i.file)}</td><td>${e(i.symbol)}</td></tr>`).join('');
}

function list(title: string, lines: string[]): string {
    return lines.length ? `<h3>${e(title)}</h3><ul>${lines.map((l) => `<li>${l}</li>`).join('')}</ul>` : '';
}

/** The words of the CLI receipt, so that both say the same. */
function originLine(origins: FixLoopModel['origins']): string {
    return origins
        ? `fix candidates confirmed in the original file: ${origins.CONFIRMED}, not checked: ${origins.NOT_CHECKED} (not checked is not verified)`
        : 'This receipt does not say whether the fix candidates were confirmed in the original file (not verified).';
}

export function renderFixLoop(m: FixLoopModel): string {
    const byId = new Map(m.items.map((i) => [i.id, i]));
    const changed = m.changedIds === undefined
        ? '<p>This receipt has no changed-item summary (backend before 3.20): see all items.</p>'
        : `<p>changed items: ${e(m.changedIds.length)} of ${e(m.items.length)} (${e(Object.entries(m.counts).map(([s, n]) => `${s} ${n}`).join(', '))}); new findings: ${e(m.newFindings)}</p>`
          + `<table>${HEAD}${rows(m.changedIds.map((id) => byId.get(id)).filter((i): i is Json => !!i))}</table>`;
    const measured = m.measurementChanges.length
        ? `<p><b>measurement changed:</b> ${e(m.measurementChanges.join(', '))}; the before and after were not measured alike.</p>` : '';
    return '<!DOCTYPE html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\';">'
        + '<style>body{font-family:var(--vscode-font-family);color:var(--vscode-foreground)}table{border-collapse:collapse}td,th{border:1px solid var(--vscode-panel-border);padding:2px 6px;text-align:left}</style></head><body>'
        + `<h2>Prove receipt: ${e(m.acceptance)}</h2><p>${e(m.meaning)}. No approval is granted by this view.</p>`
        + `<p>reasons: ${e(m.reasons.join(', ') || 'none')}</p>`
        + `<p>${e(originLine(m.origins))}</p>`
        + list('files', m.bindings.map((b) => `${e(b.name)}: <b>${e(b.state)}</b> ${e(b.detail)}`)) + `<p>${e(REFERENCE_NOTE)}</p>`
        + measured
        + list('advisory comparison (the measurements differ; not a verdict, the items stay HOLD)',
            m.items.filter((i) => i.comparison).map((i) => `<code>${e(i.id)}</code>: ${e(i.comparison.state)} ${e(i.comparison.reason)}`))
        + list('held by decision (as recorded in the receipt)', Object.entries(m.held).map(([reason, ids]) => `${e(reason)}: ${ids.map((id) => `<code>${e(id)}</code>`).join(', ')}`))
        + list('rejected and unchanged', m.rejected.map((id) => `<code>${e(id)}</code>`))
        + list('new findings', m.newItems.map((n) => `${e(n.rule)} in ${e(n.file)} (+${e(n.count)})`))
        + `<h3>changed items</h3>${changed}`
        + `<h3>all items</h3><table>${HEAD}${rows(m.items)}</table>`
        + list('what the reasons mean', Object.entries(m.meanings).map(([code, text]) => `${e(code)}: ${e(text)}`))
        + list('limits', [`tests: ${e(m.tests)}`, ...m.limits.map(e)])
        + '</body></html>';
}

/** Whether the file, links and junctions resolved, is inside one of the folders. */
export function artifactInside(file: string, folders: string[], realpath: (p: string) => string): boolean {
    const real = realpath(file);
    return folders.some((folder) => isInside(real, realpath(folder)));
}

let panel: vscode.WebviewPanel | undefined;

async function pick(title: string, required: boolean): Promise<Json | undefined | null> {
    const uris = await vscode.window.showOpenDialog({ title, canSelectMany: false, filters: { JSON: ['json'] } });
    if (!uris || uris.length === 0) { return required ? null : undefined; }
    const file = uris[0].fsPath;
    const folders = (vscode.workspace.workspaceFolders || []).map((f) => f.uri.fsPath);
    if (!artifactInside(file, folders, (p) => fs.realpathSync(p))) { throw new Error(`${file} is outside the workspace`); }
    return JSON.parse(fs.readFileSync(file, 'utf-8'));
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
