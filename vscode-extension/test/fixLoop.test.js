// Run with `npm test`. 3.20 E4: the read-only Fix Loop view shows a prove receipt beside
// the snapshot and the verify record the user picks. A matching digest is a reference
// match (the view does not re-hash a snapshot); a missing or malformed digest is invalid.
// It shows what the receipt holds by decision, rejects, the new findings, the reason
// meanings and the limits, lists the changed items first and keeps all items, reads a
// 3.19 receipt (no `changed`), refuses a file whose real path is outside the workspace,
// and never calls REVIEWABLE an approval. fixtures/fixloop is a real 3.20 backend run on
// the prove-loop project (tests/test_319_prove_loop.py): bare_except ACKed and fixed,
// pass_placeholder UNSURE (still PERSISTS same_id), todo_comment REJECTed, two new bare
// excepts under one key in app/store.py.
const { test } = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { fixLoopModel, renderFixLoop, artifactInside } = require('../.test-out/harness.js');

const FIX = path.join(__dirname, 'fixtures', 'fixloop');
const load = (name) => JSON.parse(fs.readFileSync(path.join(FIX, `${name}.json`), 'utf-8'));
const DIGEST = 'a'.repeat(64);
const items = [
    { id: 'Faaaaaaaaaaaa', state: 'FIXED_CANDIDATE', reason: 'finding_gone', rule: 'bare_except', file: 'app/loader.py', symbol: 'load' },
    { id: 'Fbbbbbbbbbbbb', state: 'PERSISTS', reason: 'moved', rule: 'lint_escape', file: 'app/data.py', symbol: 'read' },
    { id: 'Fcccccccccccc', state: 'PERSISTS', reason: 'same_id', rule: 'todo_comment', file: 'app/report.py', symbol: 'render' },
];
// A REVIEWABLE receipt as the backend writes one: a fix candidate, nothing new, nothing held.
const receipt = (extra = {}) => Object.assign({
    schema: 'ai-slop-prove-receipt/1', before_sha256: DIGEST, acceptance: 'REVIEWABLE', reasons: [],
    items, new_items: [], measurement_changes: [], tests: 'NOT_MEASURED',
    changed: { counts: { FIXED_CANDIDATE: 1, PERSISTS: 2 }, ids: ['Faaaaaaaaaaaa', 'Fbbbbbbbbbbbb'], new_findings: 0 },
}, extra);
const snapshot = (digest = DIGEST) => ({ schema: 'ai-slop-proof-snapshot/1', self_digest: digest });
const verify = (digest = DIGEST) => ({ schema: 'ai-slop-verify-record/1', before_snapshot_sha256: digest, decisions: [] });
const states = (m) => m.bindings.map((b) => b.state);

test('a digest match is a reference match; a missing or malformed digest is invalid, never a match', () => {
    assert.deepStrictEqual(states(fixLoopModel(receipt(), snapshot(), verify())), ['reference match', 'reference match']);
    assert.deepStrictEqual(states(fixLoopModel(receipt(), snapshot('b'.repeat(64)), verify('c'.repeat(64)))), ['mismatch', 'mismatch']);
    assert.deepStrictEqual(states(fixLoopModel(receipt())), ['not given', 'not given']);
    const bare = { schema: 'ai-slop-proof-snapshot/1' };
    assert.deepStrictEqual(states(fixLoopModel(receipt(), bare, { schema: 'ai-slop-verify-record/1' })), ['invalid', 'invalid']);
    assert.deepStrictEqual(states(fixLoopModel(receipt(), snapshot('A'.repeat(64)))), ['invalid', 'not given']);
    assert.throws(() => fixLoopModel(receipt({ before_sha256: '' }), bare), /before_sha256/);
    assert.match(renderFixLoop(fixLoopModel(receipt(), snapshot())), /does not prove the file is authentic/);
});

test('a snapshot of this version and of an earlier backend are both read', () => {
    for (const version of ['1', '2']) {
        const given = { schema: `ai-slop-proof-snapshot/${version}`, self_digest: DIGEST };
        assert.deepStrictEqual(states(fixLoopModel(receipt(), given)), ['reference match', 'not given']);
    }
    assert.throws(() => fixLoopModel(receipt(), { schema: 'ai-slop-proof-snapshot/3', self_digest: DIGEST }), /snapshot/);
});

test('whether a gone finding was confirmed in the original file is shown', () => {
    const seen = [Object.assign({}, items[0], { origin: 'NOT_CHECKED' }), items[1], items[2]];
    const html = renderFixLoop(fixLoopModel(receipt({ items: seen })));
    assert.match(html, /<td>finding_gone \(origin: NOT_CHECKED\)<\/td>/);
    assert.match(html, /<td>moved<\/td>/);
    assert.throws(() => fixLoopModel(receipt({ items: [Object.assign({}, items[0], { origin: 1 })] })), /items/);
});

test('how many fix candidates were confirmed and not checked stands above the items', () => {
    const head = (origins) => renderFixLoop(fixLoopModel(receipt({ origins }))).split('<h3>')[0];
    assert.match(head({ CONFIRMED: 3, NOT_CHECKED: 2 }),
        /fix candidates confirmed in the original file: 3, not checked: 2 \(not checked is not verified\)/);
    assert.match(head(undefined), /does not say whether the fix candidates were confirmed in the original file \(not verified\)/);
    for (const origins of [{ CONFIRMED: 1 }, { CONFIRMED: '3', NOT_CHECKED: 0 }, [], null, { CONFIRMED: -1, NOT_CHECKED: 0 }]) {
        assert.throws(() => fixLoopModel(receipt({ origins })), /origins/, JSON.stringify(origins));
    }
});

test('the real 3.20 receipt shows what is held by decision, rejected and new, and its limits', () => {
    const r = load('receipt');
    const m = fixLoopModel(r, load('snapshot'), load('verify'));
    assert.deepStrictEqual(states(m), ['reference match', 'reference match']);
    assert.strictEqual(m.acceptance, 'HOLD');
    const html = renderFixLoop(m);
    const unsure = r.held_by_decision.unsure[0];
    const item = r.items.find((i) => i.id === unsure);
    assert.deepStrictEqual([item.state, item.reason], ['PERSISTS', 'same_id']);  // held, though unchanged
    assert.match(html, new RegExp(`unsure: <code>${unsure}</code>`));
    assert.match(html, /unrelated_change: <code>app\/store\.py<\/code>/);
    assert.match(html, new RegExp(`rejected and unchanged</h3><ul><li><code>${r.rejected[0]}</code>`));
    assert.match(html, /bare_except in app\/store\.py \(\+2\)/);
    assert.match(html, /new findings: 2/);
    for (const code of Object.keys(r.reason_meanings)) { assert.ok(html.includes(`${code}: `), code); }
    for (const limit of r.limits) { assert.ok(html.includes(limit.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')), limit); }
    assert.match(html, /tests: NOT_MEASURED/);
    for (const i of r.items) { assert.ok(html.includes(i.id), i.id); }
});

test('the changed items come first, all items stay, REVIEWABLE is not an approval', () => {
    const html = renderFixLoop(fixLoopModel(receipt(), snapshot(), verify()));
    const [head, all] = html.split('<h3>all items</h3>');
    const changedPart = head.split('<h3>changed items</h3>')[1];
    assert.ok(changedPart.includes('Faaaaaaaaaaaa') && changedPart.includes('Fbbbbbbbbbbbb'));
    assert.ok(!changedPart.includes('Fcccccccccccc'), 'a PERSISTS same_id item is not a changed item');
    for (const i of items) { assert.ok(all.includes(i.id), i.id); }
    assert.match(head, /not an approval/);
    assert.ok(!/APPROVED/.test(html));
    assert.ok(!/<script/i.test(html), 'read-only: no script');
});

test('a measurement change is named; a 3.19 receipt still shows all items', () => {
    const changedRun = renderFixLoop(fixLoopModel(receipt({ acceptance: 'HOLD', reasons: ['measurement_changed'], measurement_changes: ['analyzed files'] })));
    assert.match(changedRun, /measurement changed:<\/b> analyzed files/);
    const old = load('receipt');
    delete old.changed;
    const model = fixLoopModel(old);
    assert.strictEqual(model.changedIds, undefined);
    assert.strictEqual(model.newFindings, 2);  // summed from new_items, not counted per key
    const html = renderFixLoop(model);
    assert.match(html, /backend before 3\.20/);
    for (const i of old.items) { assert.ok(html.includes(i.id), i.id); }
});

test('a receipt with fields of the wrong type is refused; text is escaped', () => {
    assert.throws(() => fixLoopModel({ schema: 'x' }), /receipt/);
    assert.throws(() => fixLoopModel(receipt(), { schema: 'x' }), /snapshot/);
    assert.throws(() => fixLoopModel(receipt(), snapshot(), { schema: 'x' }), /verify/);
    const bad = [
        { acceptance: 'APPROVED' },
        { items: [{ id: 1 }] },
        { items: 'all' },
        { new_items: [{ rule: 'r', file: 'f', count: '<b>2</b>' }] },
        { changed: { ids: ['x'], counts: {}, new_findings: '<i>9</i>' } },
        { changed: { ids: [1], counts: {}, new_findings: 0 } },
        { held_by_decision: { unsure: 'Fx' } },
        { rejected: [{}] },
        { measurement_changes: 'all' },
        { limits: [1] },
    ];
    for (const extra of bad) { assert.throws(() => fixLoopModel(receipt(extra)), Error, JSON.stringify(extra)); }
    const evil = receipt({ items: [Object.assign({}, items[0], { file: '<img src=x onerror=1>' })], changed: undefined });
    assert.ok(!renderFixLoop(fixLoopModel(evil)).includes('<img'));
});

test('a file whose real path leaves the workspace (a junction or link) is outside', () => {
    const base = fs.mkdtempSync(path.join(os.tmpdir(), 'fixloop-'));
    try {
        const ws = path.join(base, 'ws');
        const outside = path.join(base, 'outside');
        fs.mkdirSync(ws);
        fs.mkdirSync(outside);
        fs.writeFileSync(path.join(outside, 'receipt.json'), '{}');
        fs.writeFileSync(path.join(ws, 'receipt.json'), '{}');
        fs.symlinkSync(outside, path.join(ws, 'linked'), 'junction');
        const real = (p) => fs.realpathSync(p);
        assert.strictEqual(artifactInside(path.join(ws, 'receipt.json'), [ws], real), true);
        assert.strictEqual(artifactInside(path.join(ws, 'linked', 'receipt.json'), [ws], real), false);
        assert.strictEqual(artifactInside(path.join(outside, 'receipt.json'), [ws], real), false);
        assert.strictEqual(artifactInside(path.join(ws, 'receipt.json'), [], real), false);
    } finally {
        fs.rmSync(base, { recursive: true, force: true });
    }
});

// 3.23.1: prove names a JS/TS fix a fix candidate when its function is found again and
// its rule judged it again. fixtures/fixloop_js is a real 3.23.1 backend run (hollow
// review on): save() rethrows in its catch (a fix); load() moves its `return true` under
// an `if` (the rule does not read it: held). snapshot.json keeps only the schema and the
// digest the view binds.
test('a 3.23.1 JS/TS receipt: the fix is a candidate, the hidden one is held with its meaning', () => {
    const FIXJS = path.join(__dirname, 'fixtures', 'fixloop_js');
    const loadJs = (name) => JSON.parse(fs.readFileSync(path.join(FIXJS, `${name}.json`), 'utf-8'));
    const r = loadJs('receipt');
    const m = fixLoopModel(r, loadJs('snapshot'));
    assert.strictEqual(m.acceptance, 'HOLD');
    assert.deepStrictEqual(m.reasons, ['rule_not_decided']);
    assert.deepStrictEqual(states(m), ['reference match', 'not given']);
    const bySymbol = Object.fromEntries(m.items.map((i) => [i.symbol, [i.state, i.reason]]));
    assert.deepStrictEqual(bySymbol, { save: ['FIXED_CANDIDATE', 'finding_gone'], load: ['HOLD', 'rule_not_decided'] });
    const html = renderFixLoop(m);
    assert.ok(html.includes('rule_not_decided: a JS/TS review candidate is gone'));
    assert.ok(!/approved/i.test(html.replace(/No approval is granted by this view/g, '')));
});

// 3.23.1: an item held only because the measurement changed carries `comparison`, what
// the comparison gives when the measurements are read as equal. The view lists it as
// advice; the receipt stays HOLD and the item's own state is shown as it is.
test('an advisory comparison is listed as advice, never as the verdict; a malformed one is refused', () => {
    const advised = [{ id: 'Faaaaaaaaaaaa', state: 'HOLD', reason: 'measurement_changed', rule: 'bare_except', file: 'app/loader.py', symbol: 'load',
        comparison: { state: 'FIXED_CANDIDATE', reason: 'finding_gone', authority: 'ADVISORY_ONLY', measurement_comparable: false } }];
    const r = receipt({ acceptance: 'HOLD', reasons: ['measurement_changed', 'no_fix'], items: advised,
        measurement_changes: ['configuration, detector or engine'], changed: { counts: { HOLD: 1 }, ids: ['Faaaaaaaaaaaa'], new_findings: 0 } });
    const html = renderFixLoop(fixLoopModel(r));
    assert.match(html, /Prove receipt: HOLD/);
    assert.match(html, /advisory comparison \(the measurements differ; not a verdict, the items stay HOLD\)/);
    assert.match(html, /<code>Faaaaaaaaaaaa<\/code>: FIXED_CANDIDATE finding_gone/);
    assert.match(html, /<td>HOLD<\/td><td>measurement_changed<\/td>/);
    const bad = receipt({ items: [Object.assign({}, advised[0], { comparison: { state: 1 } })] });
    assert.throws(() => fixLoopModel(bad), /items are not well formed/);
});
