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
    mcpServerSpecs, mergeMcpJson, agentTask, configUsed, workOrderVersion, registerMcpProvider, writeIfUnchanged,
} = require('../.test-out/harness.js');

const ROOT = path.join(__dirname, '..');

test('one MCP server per workspace folder, with the interpreter of that folder', () => {
    // 3.19.1: one interpreter served every folder; slopDetector.pythonPath is read per folder.
    const specs = mcpServerSpecs([{ root: '/w/api', python: '/py/api' }, { root: '/w/web', python: '/py/web' }]);
    assert.deepStrictEqual(specs.map((s) => s.args), [
        ['-m', 'slop_detector.cli', 'mcp', '--root', '/w/api'],
        ['-m', 'slop_detector.cli', 'mcp', '--root', '/w/web'],
    ]);
    assert.deepStrictEqual(specs.map((s) => s.command), ['/py/api', '/py/web']);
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

test('3.19.1: the decisions reach prove, the work order is the agent one, tests need a profile', () => {
    // 3.19.0 asked for ACK / REJECT / UNSURE but proved without them (no --decisions),
    // asked for the auditor work order, and told the agent to run the tests unconditionally.
    const task = agentTask('### W01', '');
    const line = (word) => task.split('\n').find((l) => l.includes(word)) || '';
    assert.ok(line('slop_work_order').includes('mode "agent"'), line('slop_work_order'));
    assert.ok(task.includes('verify.json'));
    assert.ok(task.includes('--decisions verify.json'));
    assert.ok(line('slop_prove').includes('decisions'), line('slop_prove'));
    assert.match(task, /approved test profile/);
    assert.match(task, /NOT_MEASURED/);
    assert.ok(!/and run the project's tests/.test(task));
});

test('3.19.1: .mcp.json is written only when it is still what was read, inside the folder', () => {
    const io = (files, real = (p) => p) => ({
        written: undefined,
        exists: (p) => p in files,
        read: (p) => files[p],
        realpath: real,
        write(p, t) { this.written = [p, t]; },
    });
    const ok = io({ '/w/.mcp.json': '{}' });
    assert.strictEqual(writeIfUnchanged('/w/.mcp.json', '/w', '{}', 'NEW', ok), 'written');
    assert.deepStrictEqual(ok.written, ['/w/.mcp.json', 'NEW']);

    const fresh = io({});
    assert.strictEqual(writeIfUnchanged('/w/.mcp.json', '/w', undefined, 'NEW', fresh), 'written');

    const raced = io({ '/w/.mcp.json': '{"mcpServers":{"other":{}}}' });
    assert.strictEqual(writeIfUnchanged('/w/.mcp.json', '/w', '{}', 'NEW', raced), 'changed');
    assert.strictEqual(raced.written, undefined);

    const appeared = io({ '/w/.mcp.json': '{}' });
    assert.strictEqual(writeIfUnchanged('/w/.mcp.json', '/w', undefined, 'NEW', appeared), 'changed');

    const linked = io({ '/w/.mcp.json': '{}' }, (p) => (p === '/w/.mcp.json' ? '/elsewhere/.mcp.json' : p));
    assert.strictEqual(writeIfUnchanged('/w/.mcp.json', '/w', '{}', 'NEW', linked), 'outside');
    assert.strictEqual(linked.written, undefined);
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

test('3.19.1: slopDetector.pythonPath can be set per folder', () => {
    // Without a resource scope VS Code applies no folder value, so each folder's
    // MCP server would still get one interpreter.
    const pkg = JSON.parse(fs.readFileSync(path.join(ROOT, 'package.json'), 'utf-8'));
    assert.strictEqual(pkg.contributes.configuration.properties['slopDetector.pythonPath'].scope, 'resource');
});

test('3.20: the task names one config for work order, snapshot and prove only on a 3.20+ backend', () => {
    const header = '# AI-SLOP work order\nformat: x | records ai-slop-report/1 | tool ai-slop-detector 3.20.0 | engine python\n';
    assert.strictEqual(workOrderVersion(header), '3.20.0');
    assert.strictEqual(workOrderVersion('### W01 no header'), '');
    const line = (task) => task.split('\n').find((l) => l.startsWith('Config:')) || '';
    const custom = agentTask('### W01', 'cfg/strict.yaml', '3.20.0');
    for (const word of ['cfg/strict.yaml', 'config_path', 'slop_work_order', 'slop_snapshot', 'slop_prove', '--config', 'SLOP_CONFIG']) {
        assert.ok(line(custom).includes(word), word);
    }
    assert.ok(!custom.includes("read the project's own"), 'no old mismatch note on 3.20');
    assert.ok(line(agentTask('### W01', '', '3.21.2')).includes(".slopconfig.yaml"));
    assert.ok(line(agentTask('### W01', '', '4.0.0')));
    for (const old of ['3.19.1', '3.9.9', '']) {
        const task = agentTask('### W01', 'cfg/strict.yaml', old);
        assert.strictEqual(line(task), '', old);
        assert.ok(task.includes("read the project's own .slopconfig.yaml"), old);
        assert.ok(!agentTask('### W01', '', old).includes('config'), old);
    }
});

test('3.20 E4a-001: the task names the config the scan read, absolute, and the backend it came from', () => {
    const cwd = path.resolve('/w/project/src');
    assert.strictEqual(configUsed('../cfg/strict.yaml', cwd), path.resolve('/w/project/cfg/strict.yaml'));
    assert.strictEqual(configUsed('', cwd), '');
    const task = agentTask('### W01', configUsed('../cfg/strict.yaml', cwd), '3.20.0');
    assert.ok(task.includes(path.resolve('/w/project/cfg/strict.yaml')));
    assert.match(task, /backend 3\.20\.0; if your MCP server runs another backend, check that it accepts config_path and whether its SLOP_CONFIG differs/);
    assert.ok(!/measure alike;/.test(task), 'one config is named, identical measurement is not claimed');
});
