// Run with `npm test`. "Show Gate Decision" reads the JSON of the same gate CI uses
// (`--ci-mode hard --ci-report --json`). The fixtures are the stdout of backend 3.24.2
// (the file path shortened).
const { test } = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const { parseGateDecision, isInside } = require('../.test-out/harness.js');

const stdout = (name) => fs.readFileSync(path.join(__dirname, 'fixtures', name), 'utf8');
const FAIL = 'backend-3.24.2-ci-gate-fail.json';

test('a passing gate is read', () => {
    const gate = parseGateDecision(stdout('backend-3.24.2-ci-gate-pass.json'));
    assert.deepStrictEqual(gate, { status: 'PASS', allowed: true, message: 'File quality: PASS', score: 0 });
});

test('a failing gate is read', () => {
    const gate = parseGateDecision(stdout(FAIL));
    assert.deepStrictEqual(gate, { status: 'FAIL', allowed: false, message: 'File FAILED quality gate', score: 100 });
});

test('output that is not the gate report gives none, never a guess', () => {
    const real = JSON.parse(stdout(FAIL));
    const cases = ['', 'not json', '[]', 'null', '{"deficit_score": 1}', '[Gate Decision]\n  Status   : PASS\n  Allowed  : True\n'];
    const changed = [{ verdict: 'fine' }, { verdict: undefined }, { should_fail_build: 'no' }, { should_fail_build: undefined },
        { message: 1 }, { deficit_score: null }, { mode: 'soft' }];
    for (const extra of changed) { cases.push(JSON.stringify(Object.assign({}, real, extra))); }
    for (const text of cases) { assert.strictEqual(parseGateDecision(text), undefined, text); }
});

test('a contradictory gate gives none', () => {
    const real = JSON.parse(stdout(FAIL));
    assert.strictEqual(parseGateDecision(JSON.stringify(Object.assign({}, real, { verdict: 'pass' }))), undefined);
    assert.strictEqual(parseGateDecision(JSON.stringify(Object.assign({}, real, { should_fail_build: false }))), undefined);
});

test('isInside: a hook target inside or outside the workspace folder', () => {
    const w = String.raw;
    assert.strictEqual(isInside(w`C:\work\repo\.git\hooks\pre-commit`, w`c:\Work\Repo`, 'win32'), true);
    assert.strictEqual(isInside(w`C:\work\main\.git\hooks\pre-commit`, w`C:\work\repo`, 'win32'), false);
    assert.strictEqual(isInside(w`C:\work\repo-other\hooks\pre-commit`, w`C:\work\repo`, 'win32'), false);
    assert.strictEqual(isInside(w`D:\hooks\pre-commit`, w`C:\work\repo`, 'win32'), false);
    assert.strictEqual(isInside('/home/u/repo/.git/hooks/pre-commit', '/home/u/repo', 'linux'), true);
    assert.strictEqual(isInside('/home/u/shared-hooks/pre-commit', '/home/u/repo', 'linux'), false);
    assert.strictEqual(isInside('/home/u/Repo/.git/hooks/pre-commit', '/home/u/repo', 'linux'), false);
});
