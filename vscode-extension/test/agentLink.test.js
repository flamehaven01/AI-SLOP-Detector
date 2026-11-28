// Run with `npm test`. Extension 3.19.0 links VS Code to the backend 3.19.0 fix loop:
// the MCP server for agents in VS Code (registered only where the API exists), a
// .mcp.json entry for Claude Code written only on request and never over an
// existing one, and the "Fix with Agent" task, which edits nothing and says that
// VERIFY takes the ids of the project snapshot (a work order cut from a scan of
// one file names its items by that file's path, so their ids differ).
const { test } = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const {
    mcpServerSpecs, mergeMcpJson, agentTask, registerMcpProvider,
} = require('../.test-out/harness.js');

const ROOT = path.join(__dirname, '..');

test('one MCP server per workspace folder, confined to that folder', () => {
    const specs = mcpServerSpecs(['/w/api', '/w/web'], '/py/python');
    assert.deepStrictEqual(specs.map((s) => s.args), [
        ['-m', 'slop_detector.cli', 'mcp', '--root', '/w/api'],
        ['-m', 'slop_detector.cli', 'mcp', '--root', '/w/web'],
    ]);
    assert.ok(specs.every((s) => s.command === '/py/python'));
    assert.notStrictEqual(specs[0].label, specs[1].label);
});

test('the provider is registered only where VS Code has the MCP API', () => {
    assert.strictEqual(registerMcpProvider(undefined, () => []), undefined);
    assert.strictEqual(registerMcpProvider({}, () => []), undefined);
    const calls = [];
    const lm = { registerMcpServerDefinitionProvider: (id, p) => { calls.push([id, p]); return { dispose() {} }; } };
    assert.ok(registerMcpProvider(lm, () => ['x']));
    assert.strictEqual(calls[0][0], 'ai-slop-detector');
    assert.deepStrictEqual(calls[0][1].provideMcpServerDefinitions(), ['x']);
});

test('.mcp.json: added next to other servers, never over an existing entry', () => {
    const fresh = mergeMcpJson(undefined, '/py/python', '/w/api');
    assert.strictEqual(fresh.outcome, 'written');
    assert.deepStrictEqual(JSON.parse(fresh.text).mcpServers['ai-slop-detector'].args,
        ['-m', 'slop_detector.cli', 'mcp', '--root', '/w/api']);

    const other = JSON.stringify({ mcpServers: { git: { command: 'git-mcp' } } });
    const merged = JSON.parse(mergeMcpJson(other, '/py/python', '/w/api').text);
    assert.deepStrictEqual(merged.mcpServers.git, { command: 'git-mcp' });
    assert.ok(merged.mcpServers['ai-slop-detector']);

    const mine = JSON.stringify({ mcpServers: { 'ai-slop-detector': { command: 'custom' } } });
    assert.deepStrictEqual(mergeMcpJson(mine, '/py/python', '/w/api'), { outcome: 'present' });
    assert.deepStrictEqual(mergeMcpJson('{ not json', '/py/python', '/w/api'), { outcome: 'invalid' });
});

test('the agent task keeps the item, names the loop and the project ids, edits nothing', () => {
    const item = '### W01 bare_except\nverify: ...';
    const task = agentTask(item, '');
    assert.ok(task.startsWith(item));
    for (const word of ['slop_snapshot', 'slop_prove', 'project snapshot']) {
        assert.ok(task.includes(word), word);
    }
    assert.ok(!task.includes('config'), 'no config note without a custom config');
    assert.ok(agentTask(item, 'cfg/strict.yaml').includes('cfg/strict.yaml'));
});

test('the legacy Auto-Fix is labeled deprecated and unverified, the walkthrough agrees', () => {
    const pkg = JSON.parse(fs.readFileSync(path.join(ROOT, 'package.json'), 'utf-8'));
    const autoFix = pkg.contributes.commands.find((c) => c.command === 'slop-detector.autoFix');
    assert.match(autoFix.title, /deprecated/i);
    assert.deepStrictEqual(pkg.contributes.mcpServerDefinitionProviders,
        [{ id: 'ai-slop-detector', label: 'AI-SLOP Detector' }]);
    const step = fs.readFileSync(path.join(ROOT, 'media', 'step-fix.md'), 'utf-8');
    assert.ok(!/bare excepts/i.test(step), 'the bare_except patch was removed in 3.19');
    assert.match(step, /prove/);
    const calibration = fs.readFileSync(path.join(ROOT, 'src', 'calibration.ts'), 'utf-8');
    assert.ok(!calibration.includes("'Apply Fixes'") && !calibration.includes('Fixes applied'));
});
