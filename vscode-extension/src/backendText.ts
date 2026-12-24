/** Reading the backend's gate report, and path checks on what it reports; no
 *  VS Code API, so it is tested on real backend output. */

import * as path from 'path';

export interface GateDecision {
    status: 'PASS' | 'WARN' | 'FAIL';
    allowed: boolean;
    message: string;
    score: number;
}

/** The report of `--ci-mode hard --ci-report --json`, the gate CI uses. Output
 *  that is not that report, an unknown verdict or a contradiction (a FAIL that
 *  should not fail the build) gives undefined (never guessed). */
export function parseGateDecision(stdout: string): GateDecision | undefined {
    let report: any;
    try { report = JSON.parse(stdout); } catch { return undefined; }
    if (report?.mode !== 'hard' || !['pass', 'warn', 'fail'].includes(report.verdict)) { return undefined; }
    if (report.should_fail_build !== (report.verdict === 'fail')) { return undefined; }
    if (typeof report.message !== 'string' || typeof report.deficit_score !== 'number') { return undefined; }
    return {
        status: report.verdict.toUpperCase(),
        allowed: !report.should_fail_build,
        message: report.message,
        score: report.deficit_score,
    };
}

/** Whether `target` is `folder` or inside it, compared case-insensitively on
 *  Windows (both are absolute, already resolved paths). */
export function isInside(target: string, folder: string, platform: string = process.platform): boolean {
    const p = platform === 'win32' ? path.win32 : path.posix;
    const norm = (s: string) => (platform === 'win32' ? p.normalize(s).toLowerCase() : p.normalize(s));
    const rel = p.relative(norm(folder), norm(target));
    return rel === '' || (!rel.startsWith('..') && !p.isAbsolute(rel));
}
