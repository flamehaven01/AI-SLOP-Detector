// Run with `npm test`. 3.20 E4: the read-only Fix Loop view shows a prove receipt bound
// to the snapshot and the verify record the user picks. It checks the bindings by the
// snapshot digest, lists the changed items first and keeps all of them, names any
// measurement change, reads a 3.19 receipt (no `changed`), and never calls REVIEWABLE
// an approval.
const { test } = require('node:test');
const assert = require('node:assert');
const { fixLoopModel, renderFixLoop } = require('../.test-out/harness.js');

const DIGEST = 'a'.repeat(64);
const items = [
    { id: 'Faaaaaaaaaaaa', state: 'FIXED_CANDIDATE', reason: 'finding_gone', rule: 'bare_except', file: 'app/loader.py', symbol: 'load' },
    { id: 'Fbbbbbbbbbbbb', state: 'PERSISTS', reason: 'moved', rule: 'lint_escape', file: 'app/data.py', symbol: 'read' },
    { id: 'Fcccccccccccc', state: 'PERSISTS', reason: 'same_id', rule: 'todo_comment', file: 'app/report.py', symbol: 'render' },
];
const receipt = (extra = {}) => Object.assign({
    schema: 'ai-slop-prove-receipt/1', before_sha256: DIGEST, acceptance: 'REVIEWABLE', reasons: [],
    items, new_items: [{ rule: 'bare_except', file: 'app/store.py', count: 2 }], measurement_changes: [],
    tests: 'NOT_MEASURED',
    changed: { counts: { FIXED_CANDIDATE: 1, PERSISTS: 2 }, ids: ['Faaaaaaaaaaaa', 'Fbbbbbbbbbbbb'], new_findings: 2 },
}, extra);
const snapshot = (digest = DIGEST) => ({ schema: 'ai-slop-proof-snapshot/1', self_digest: digest });
const verify = (digest = DIGEST) => ({ schema: 'ai-slop-verify-record/1', before_snapshot_sha256: digest, decisions: [] });

test('bindings are checked by the snapshot digest; a missing file is not given, not bound', () => {
    const bound = fixLoopModel(receipt(), snapshot(), verify()).bindings.map((b) => b.state);
    assert.deepStrictEqual(bound, ['bound', 'bound']);
    const other = fixLoopModel(receipt(), snapshot('b'.repeat(64)), verify('c'.repeat(64))).bindings.map((b) => b.state);
    assert.deepStrictEqual(other, ['mismatch', 'mismatch']);
    assert.deepStrictEqual(fixLoopModel(receipt()).bindings.map((b) => b.state), ['not given', 'not given']);
});

test('the changed items come first, all items stay, REVIEWABLE is not an approval', () => {
    const html = renderFixLoop(fixLoopModel(receipt(), snapshot(), verify()));
    const [head, all] = html.split('<h3>all items</h3>');
    assert.ok(head.includes('Faaaaaaaaaaaa') && head.includes('Fbbbbbbbbbbbb'));
    assert.ok(!head.includes('Fcccccccccccc'), 'a PERSISTS same_id item is not a changed item');
    for (const i of items) { assert.ok(all.includes(i.id), i.id); }
    assert.match(head, /new findings: 2/);
    assert.match(head, /not an approval/);
    assert.ok(!/APPROVED/.test(html));
    assert.match(all, /tests: NOT_MEASURED/);
    assert.ok(!/<script/i.test(html), 'read-only: no script');
});

test('a measurement change is named; a 3.19 receipt still shows all items', () => {
    const changedRun = renderFixLoop(fixLoopModel(receipt({ acceptance: 'HOLD', reasons: ['measurement_changed'], measurement_changes: ['analyzed files'] })));
    assert.match(changedRun, /measurement changed:<\/b> analyzed files/);
    const old = receipt();
    delete old.changed;
    const model = fixLoopModel(old);
    assert.strictEqual(model.changedIds, undefined);
    assert.strictEqual(model.newFindings, 2);  // summed from new_items, not counted per key
    const html = renderFixLoop(model);
    assert.match(html, /backend before 3\.20/);
    for (const i of items) { assert.ok(html.includes(i.id), i.id); }
});

test('a file that is not what it claims is refused, and text is escaped', () => {
    assert.throws(() => fixLoopModel({ schema: 'x' }), /receipt/);
    assert.throws(() => fixLoopModel(receipt(), { schema: 'x' }), /snapshot/);
    assert.throws(() => fixLoopModel(receipt(), snapshot(), { schema: 'x' }), /verify/);
    const evil = receipt({ items: [Object.assign({}, items[0], { file: '<img src=x onerror=1>' })] });
    assert.ok(!renderFixLoop(fixLoopModel(evil)).includes('<img'));
});
