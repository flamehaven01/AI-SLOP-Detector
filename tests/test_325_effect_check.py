"""3.25: the question `prove` asks of changed code, asked directly: does it do anything.

test_325_still_nothing.py runs whole snapshots and receipts; here each kind of statement has
a body that does nothing and one, as close to it as can be, that does something.
"""

from __future__ import annotations

import ast
import hashlib
import sys
from pathlib import Path

import pytest

from slop_detector.service.effect_check import does_nothing, idle_places, still_dropped, still_idle

NOTHING = """
pass
---
...
---
"text"
---
x
---
x.name
---
x + 1
---
lambda: send(x)
---
global g
---
y = x
---
y, *z = x
---
y: int = 1
---
y: int
---
y = 1
y += x
---
del x
---
import json
---
import os.path
---
from json import dumps as d
---
def inner(): return send(x)
---
async def inner(): send(x)
---
class Inner: pass
---
class Inner:
    def method(self): return send(self)
---
class Inner:
    value = 1
---
assert True
---
assert 1 == 1
---
return
---
return None
---
y = None
return y
---
y: object = None
return y
---
if x: pass
---
if x: y = 1
else: y = 2
---
if False: send(x)
---
if False: send(x)
else: pass
---
if 0: send(x)
elif x: pass
---
if True: pass
else: send(x)
---
if True: return
send(x)
---
return
send(x)
---
while False: send(x)
---
while x: pass
else: pass
---
while x:
    break
---
for y in x: pass
---
for y in x: continue
else: pass
---
with x: pass
---
with x as y: pass
---
try: pass
except ValueError: pass
else: pass
finally: pass
---
y = [n for n in x if n]
---
y = 1
def inner():
    global y
    y = 2
---
y = 1
def inner():
    nonlocal y
    y = 2
---
y = None
def inner():
    y = 1
return y
---
y = None
z = [y for y in x]
return y
---
if x: return
else: return
send(x)
---
y = None
def inner():
    nonlocal y
    y = 1
return y
"""
SOMETHING = """
y = 1
return y
---
y = None
import json as y
return y
---
x.y = None
---
send(x)
---
x.name = 1
---
x[0] = 1
---
x.name += 1
---
y, x.name = x
---
y = send(x)
---
y: int = send(x)
---
y = 1
y += send(x)
---
x.name: int = 1
---
del x[0]
---
del x.name
---
global g
g = x
---
global g
g += 1
---
global g
del g
---
global g
import g
---
global g
import g.sub
---
global g
from json import dumps as g
---
global g
def g(): return 1
---
global g
class g: pass
---
global g
for g in x: pass
---
global g
with x as g: pass
---
yield
---
yield x
---
yield from x
---
raise ValueError
---
return x
---
return 0
---
return send(x)
---
return y
---
y = None
y = x
return y
---
y = None
for y in x: pass
return y
---
x = None
return x
---
assert x
---
assert False
---
assert send()
---
def inner(y=send(x)): return y
---
@x
def inner(): return 1
---
@x
class Inner: pass
---
class Inner(x): pass
---
class Inner(metaclass=x): pass
---
class Inner:
    send(1)
---
if send(x): pass
---
if x: send(x)
---
if x: pass
else: send(x)
---
if True: send(x)
---
if False: pass
else: send(x)
---
if False: return
send(x)
---
if x: return
send(x)
---
while send(x): pass
---
while x: send(x)
---
while x: pass
else: send(x)
---
while True: send(x)
---
while False: pass
else: send(x)
---
for y in send(x): pass
---
for x.name in x: pass
---
for y in x: send(y)
---
for y in x: pass
else: send(x)
---
with send(x): pass
---
with x: send(x)
---
with x as x.name: pass
---
try: send(x)
except ValueError: pass
---
try: pass
except ValueError: send(x)
---
try: pass
except ValueError: pass
else: send(x)
---
try: pass
finally: send(x)
---
y = [send(n) for n in x]
---
def inner():
    y = None
return y
---
y = None
import y
return y
---
y = None
def y(): pass
return y
---
y = None
class y: pass
return y
---
y = None
with x as y: pass
return y
---
y = None
y += x
return y
---
if x: return
else: pass
send(x)
"""
NOTHING_38 = """
(y := x)
"""
SOMETHING_38 = """
global g
(g := x)
"""
NOTHING_310 = """
match x:
    case 1: pass
    case [y, *z]: pass
    case {**w}: pass
"""
SOMETHING_310 = """
match send(x):
    case 1: pass
---
match x:
    case 1: send(x)
---
match x:
    case 1 if send(x): pass
---
global g
match x:
    case [g]: pass
---
global g
match x:
    case {**g}: pass
---
y = None
match x:
    case [y]: pass
return y
"""


def _cases(text):
    return [part.strip("\n") for part in text.split("---\n")]


def _function(body, head="def f(x):"):
    rows = "\n".join("    " + row for row in body.split("\n"))
    return ast.parse(f"{head}\n{rows}\n").body[0]


@pytest.mark.parametrize("body", _cases(NOTHING) + _cases(NOTHING_38))
def test_nothing(body):
    assert does_nothing(_function(body))
    assert does_nothing(_function(body, "async def f(x):"))


@pytest.mark.parametrize("body", _cases(SOMETHING) + _cases(SOMETHING_38))
def test_something(body):
    assert not does_nothing(_function(body))


@pytest.mark.skipif(sys.version_info < (3, 10), reason="match")
def test_match():
    assert [b for b in _cases(NOTHING_310) if not does_nothing(_function(b))] == []
    assert [b for b in _cases(SOMETHING_310) if does_nothing(_function(b))] == []


def test_an_await_and_an_async_block_do_something():
    for body in ("await x", "async for y in send(x): pass", "async with send(x): pass"):
        assert not does_nothing(_function(body, "async def f(x):"))
    for body in ("async for y in x: pass", "async with x: pass"):
        assert does_nothing(_function(body, "async def f(x):"))


def test_a_class_does_nothing_when_each_of_its_methods_does():
    def of(text):
        return does_nothing(ast.parse(text).body[0])

    idle, busy = "    def a(self): pass\n", "    def b(self): return 1\n"
    assert of("class A:\n" + idle)
    assert of("class A:\n    async def a(self): pass\n")
    assert not of("class A:\n" + idle + busy)
    assert not of("class A:\n    value = 1\n")


HANDLER = (
    "def f(x):\n    y = 1\n    try:\n        y = x()\n    except OSError as e:\n%s    return y\n"
)


@pytest.mark.parametrize(
    "body, dropped",
    [
        ("pass", True),
        ("e", True),
        ("z = e", True),
        ("z = e\nz", True),
        ("if x: pass", True),
        ("y = 2", False),
        ("y: int = 2", False),
        ("return", False),
        ("return None", False),
        ("raise", False),
        ("x(e)", False),
        ("x.failed = True", False),
        ("z = 1\nz = 2", True),
    ],
)
def test_a_handler_that_drops_the_error(body, dropped):
    text = HANDLER % "".join(f"        {row}\n" for row in body.split("\n"))
    assert idle_places(ast.parse(text), "m")[1] == ({"f": [[5, ""]]} if dropped else {})


def test_a_name_another_function_has_for_itself_is_not_read():
    text = "def f(x):\n    try:\n        x()\n    except E:\n        y = 1\n    return %s\n"
    for own in (
        "[y for y in x]",
        "(lambda y: y)",
        "(lambda: [y for y in x])",
        "(lambda y: lambda: y)",
        "(lambda y: lambda z: y)",
        "(lambda y: [y for z in x])",
    ):
        assert idle_places(ast.parse(text % own), "m")[1] == {"f": [[4, ""]]}, own
    for read in ("y", "(lambda: y)", "(lambda z: y)", "[z for z in y]", "[y for y in y]"):
        assert idle_places(ast.parse(text % read), "m")[1] == {}, read


def test_a_name_that_is_only_set_again_is_not_read():
    text = "def f(x):\n    y = 0\n    try:\n        x()\n    except E:\n        y = 1\n"
    assert idle_places(ast.parse(text), "m")[1] == {"f": [[5, ""]]}


@pytest.mark.skipif(sys.version_info < (3, 10), reason="match")
def test_a_match_at_module_level_that_binds_nothing():
    text = "try:\n    x()\nexcept E:\n    match z:\n        case %s: pass\n"
    assert idle_places(ast.parse(text % "1"), "m")[1] == {"m": [[3, ""]]}
    assert idle_places(ast.parse(text % "y"), "m")[1] == {}


def test_a_handler_in_a_loop_that_goes_on_is_a_decision():
    for word in ("continue", "break"):
        text = f"def f(x):\n    for y in x:\n        try:\n            y()\n        except E:\n            {word}\n"
        assert idle_places(ast.parse(text), "m")[1] == {}


def test_a_handler_that_sets_a_name_of_the_module():
    text = "def f(x):\n    global g\n    try:\n        x()\n    except E:\n        g = 1\n"
    assert idle_places(ast.parse(text), "m")[1] == {}
    assert idle_places(ast.parse(text.replace("global g", "x")), "m")[1] == {"f": [[5, ""]]}


@pytest.mark.parametrize("sets", ["y = 1", "import y", "def y(): pass", "for y in (): pass"])
def test_at_module_and_class_level_any_name_can_be_read(sets):
    text = f"try:\n    x()\nexcept E:\n    {sets}\n"
    assert idle_places(ast.parse(text), "m")[1] == {}
    inside = "class A:\n" + "".join(f"    {row}\n" for row in text.splitlines())
    assert idle_places(ast.parse(inside), "m")[1] == {}
    assert idle_places(ast.parse(text.replace(sets, "0")), "m")[1] == {"m": [[3, ""]]}
    assert idle_places(ast.parse(inside.replace(sets, "0")), "m")[1] == {"A": [[4, ""]]}


@pytest.mark.parametrize(
    "imports, used, drops",
    [
        ("from contextlib import suppress", "suppress(E)", True),
        ("from contextlib import suppress as s", "s(E)", True),
        ("from contextlib import closing as s", "s(E)", False),
        ("from other import suppress", "suppress(E)", False),
        ("import contextlib", "contextlib.suppress(E)", True),
        ("import contextlib", "contextlib.closing(E)", False),
        ("from contextlib import suppress", "open(suppress)", False),
        ("from contextlib import suppress", "open(x), suppress(E)", True),
        ("from contextlib import suppress", "suppress", False),
    ],
)
def test_suppress(imports, used, drops):
    text = f"{imports}\n\n\ndef f(x):\n    with {used}:\n        x()\n"
    assert idle_places(ast.parse(text), "m")[1] == ({"f": [[5, ""]]} if drops else {})


def test_the_places_of_a_file_are_named_as_the_report_names_them():
    text = (
        "@mark\ndef a(): pass\n\n\nclass B:\n    @mark\n    def c(self):\n        pass\n\n"
        "    def d(self):\n        def e(): pass\n        return e\n\n\ndef a():\n    pass\n"
        "\n\nif x:\n    def g(): pass\n"
    )
    idle, silent = idle_places(ast.parse(text), "m")
    assert {k: sorted(v) for k, v in idle.items()} == {
        "a": [[1, 2], [15, 16]],
        "B.c": [[6, 8]],
        "B.d.e": [[11, 11]],
        "g": [[20, 20]],
    }
    assert silent == {}


def test_each_range_a_finding_was_in_has_to_stop_being_idle():
    before = [[1, 2], [5, 6], [9, 10]]
    assert still_idle([1], before, before)
    assert not still_idle([1], before, before[1:])
    assert not still_idle([2], before, before[1:])
    assert still_idle([1, 5], before, before[1:])
    assert not still_idle([1, 2], before, before[1:])
    assert still_idle([3], before, [*before, [12, 13]])
    assert not still_idle([3], before, before)
    assert not still_idle([], [], [])


def test_each_error_that_went_has_to_stop_being_dropped():
    before = [[1, "a"], [5, "b"], [9, "b"]]
    assert still_dropped(1, [1], before, before)
    assert not still_dropped(1, [1], before, before[1:])
    assert still_dropped(5, [5], before, before)
    assert not still_dropped(5, [5], before, [[1, "a"], [9, "b"]])
    assert still_dropped(5, [5, 9], before, [[1, "a"], [9, "b"]])
    assert not still_dropped(5, [5, 9], before, [[1, "a"]])
    assert not still_dropped(1, [1, 5, 9], before, [[5, "b"], [9, "b"]])


# --- JS/TS and Go -----------------------------------------------------------------------------

JS_NOTHING = """
let y; [/* c */ y] = a;
---
return /* c */ null;
---

---
;
---
// a comment
---
0;
---
a;
---
let y;
---
var y = a; y = 2; y += 1; y++;
---
const y = [1, a.b];
---
a = 1;
---
if (a) {} else {}
---
if (a) { b; }
---
if (false) { send(a); }
---
if (0) { send(a); } else { b; }
---
if (false) send(a); else if (a) {}
---
while (false) { send(a); }
---
while (a) {}
---
do {} while (a);
---
for (let i = 0; i < 3; i++) {}
---
for (const k of a) {}
---
for (let k of a) { k = 1; }
---
for (a of b) {}
---
try {} catch (e) {} finally {}
---
label: for (;;) {}
---
return;
---
return undefined;
---
return null;
---
return void 0;
---
return; send(a);
---
function inner() { send(a); }
---
function* inner() { send(a); }
---
class A { m() { send(a); } }
---
const f = () => send(a);
---
-a;
---
switch (a) {}
---
switch (a) { case 1: b; break; default: }
---
switch (a) { case 1: return; send(a); }
---
if (true) {} else { send(a); }
---
if (true) { return; } send(a);
---
if (a) { return; } else { return; } send(a);
---
for (; false; ) { send(a); }
---
for (const k of a) { continue; send(a); }
---
let y; [y, a] = b;
---
({ x: a } = b);
---
(a) = 1;
---
var y; { y = 1; }
---
{ let total = 1; total = 2; }
---
return void a;
---
return (undefined);
---
class A { x = send(a); }
---
let r; return r;
---
const r = null; return r;
---
let r = undefined; const s = r; return s;
---
let r = null; const g = () => { r = 1; }; return r;
"""
JS_SOMETHING = """
return !a;
---
var y = null; var y = a; return y;
---
send(a);
---
new Map();
---
total = a;
---
total += a;
---
total++;
---
a.x = 1;
---
a.x++;
---
[a.x] = b;
---
let y = send(a);
---
let y = (total = 1);
---
a && send(a);
---
delete a.x;
---
throw a;
---
return a;
---
return 1;
---
return "a";
---
return send(a);
---
if (send(a)) {}
---
if (a) { send(a); }
---
if (a) {} else { send(a); }
---
if (true) { send(a); }
---
if (false) {} else { send(a); }
---
if (a) { return; } send(a);
---
while (a) { send(a); }
---
while (send(a)) {}
---
for (const k of send(a)) {}
---
for (const k of a) { send(k); }
---
for (total of a) {}
---
for (a.x in b) {}
---
for (;; total++) {}
---
try { send(a); } catch (e) {}
---
try {} catch (e) { send(e); }
---
try {} finally { send(a); }
---
switch (a) { case 1: send(a); }
---
class A { static x = send(a); }
---
function inner() {} send(a);
---
return false;
---
return "";
---
return 0;
---
{ let total = 1; } total = 2;
---
function inner() { var total; } total = 1;
---
try {} catch (e) { total = 1; }
---
try {} catch (e) {} e = 1;
---
for (let k of a) {} k = 1;
---
[total] = b;
---
({ x: total } = b);
---
({ x: a.y } = b);
---
[a = send(b)] = b;
---
(total) = 1;
---
if (a) return; else send(a);
---
if (a) { return; } else {} send(a);
---
if (true) { send(a); } else {}
---
return void send(a);
---
switch (send(a)) {}
---
switch (a) { case 1: return; case 2: send(a); }
---
class A { static { send(a); } }
---
class A { [send(a)]() {} }
---
let r = null; r = 1; return r;
---
let r = null; if (a) { r = b; } return r;
---
const { r } = b; return r;
---
let r = null; { let r = 2; return r; }
---
for (const k of [1]) { return k; }
---
let r = 0; return r;
---
return total;
---
let r = null; [r] = [1]; return r;
---
var r = s; var s = r; return r;
---
let r = null; const { x: q = 1 } = b; return q;
"""
JS_EXTRA = """
async function f(a, b) { await a; }
---
function* f(a, b) { yield a; }
---
const f = (a) => a;
---
const f = a => send(a);
---
function f(a = other) { other = 2; }
---
function f({ a: b }) { a = 2; }
---
function f(a = send()) {}
---
function f({ a = send() }) {}
---
function outer() { let y; function f(a) { y = 1; } return f; }
---
function f(a) { f = 1; }
"""
JS_EXTRA_NOTHING = """
const f = (a) => null;
---
const f = (a) => {};
---
const o = { f(a) { a = 1; } };
---
function f(a = 1, ...b) { a = 2; b = 3; }
---
function f({ a, b: c, d = 1 }, [e]) { a = c = d = e = 2; }
---
function f(a) { let { b, ...c } = a; b = c = 1; }
---
const f = a => { a = 1; };
---
function f(a) { try {} catch (e) { e = 1; } }
---
const g = function f(a) { a = 1; };
"""
TS_NOTHING = """
function f(a: number, b?: string) { a = 1; b = "x"; }
---
function f(a: number) { type T = string; interface I { x: T } }
---
function f(a: number) { return undefined as any; }
---
function f(a: number) { enum E { A } }
---
class C { f(a: number): void {} }
"""


def _js(tmp_path, text, suffix="js"):
    for name in ("tree_sitter_typescript", "tree_sitter_javascript"):
        pytest.importorskip(name)
    from slop_detector.languages.idle_code import idle_places as places

    path = tmp_path / f"a.{suffix}"
    path.write_bytes(text.encode())
    found = places(path, hashlib.sha256(text.encode()).hexdigest(), "javascript")
    assert found is not None
    return any(name.split(".")[-1] == "f" for name in found[0])


def test_js(tmp_path):
    def f(body):
        return f"function f(a, b) {{ {body}\n}}\n"

    assert [b for b in _cases(JS_NOTHING) if not _js(tmp_path, f(b))] == []
    assert [b for b in _cases(JS_SOMETHING) if _js(tmp_path, f(b))] == []
    assert [b for b in _cases(JS_EXTRA_NOTHING) if not _js(tmp_path, b + "\n")] == []
    assert [b for b in _cases(JS_EXTRA) if _js(tmp_path, b + "\n")] == []
    assert [b for b in _cases(TS_NOTHING) if not _js(tmp_path, b + "\n", "ts")] == []


def test_a_js_class_is_not_a_function_that_does_nothing(tmp_path):
    assert not _js(tmp_path, "class f {}\n")


@pytest.mark.parametrize("held", ["private a: A", "readonly a: A", "public readonly a = 1"])
def test_a_constructor_that_keeps_its_parameter_does_something(tmp_path, held):
    """`constructor(private a: A) {}` sets `this.a`."""
    pytest.importorskip("tree_sitter_typescript")
    from slop_detector.languages.idle_code import idle_places as places

    for given, idle in ((held, False), ("a: A", True)):
        text = f"class C {{ constructor({given}) {{}} }}\n"
        (tmp_path / "a.ts").write_bytes(text.encode())
        digest = hashlib.sha256(text.encode()).hexdigest()
        found = places(tmp_path / "a.ts", digest, "javascript")
        assert ("C.constructor" in found[0]) is idle


GO_NOTHING = """
var a, b int;; b = 2;; _ = b;; return a
---

---
// a comment
---
_ = x
---
y := 1;; y++;; y--;; _ = y
---
var y int = x;; y = 2;; y += 1
---
const c = 1
---
type T int
---
x = 2
---
if x > 0 { }
---
if x > 0 { } else { }
---
if false { send(x) }
---
if y := x; y > 0 { }
---
for i := 0; i < 3; i++ { }
---
for range m { }
---
for k, v := range m { _, _ = k, v }
---
for k := range m { k = 1 }
---
for x = range m { }
---
return nil
---
return nil, nil
---
return 0, ""
---
return
---
return nil;; send(x)
---
f := func() { send(x) };; _ = f
---
switch x { }
---
switch x {;; case 1:;; default:;; }
---
switch y := x; y {;; case 1:;; y = 2;; }
---
switch y := x.(type) {;; case int:;; y = 1;; }
---
if true { } else { send(x) }
---
if x > 0 { return } else { return };; send(x)
---
for { break }
---
for i := range m { i++ }
---
y := 1;; {;; y := 2;; y = 3;; _ = y;; };; y = 4
---
var (;; p = 1;; q = p;; );; p, q = q, p
---
L:;; for range m { continue L }
---
(x) = 2
---
return (nil)
---
y := x;; y, z := 1, 2;; _, _ = y, z
---
return out
---
var y int;; return y
---
var y, z = 0, "";; return y, z
---
y := 0;; z := y;; return z
---
y := 0;; f := func() { y = 1 };; _ = f;; return y
"""
GO_SOMETHING = """
v, ok := m[x];; _ = v;; return ok
---
return -x
---
send(x)
---
go send(x)
---
defer send(x)
---
out = problem
---
m[x] = 1
---
total = 1
---
total++
---
s.count++
---
*p = 1
---
y := send(x);; _ = y
---
var y = send(x);; _ = y
---
x, total = 1, 2
---
<-done
---
done <- x
---
panic("x")
---
return x
---
return nil, problem
---
return 1
---
if x > 0 { send(x) }
---
if x > 0 { } else { send(x) }
---
if send(x) { }
---
if y := send(x); y { }
---
if x > 0 { return };; send(x)
---
for k := range m { send(k) }
---
for total = range m { }
---
for _, s.last = range m { }
---
for range send(x) { }
---
switch x { case 1: send(x) }
---
select { }
---
{;; total := x;; _ = total;; };; total = x
---
if total := x; total > 0 { };; total = 1
---
f := func() { total := 1;; _ = total };; _ = f;; total = 1
---
out, y := problem, 1;; _ = y
---
if y := send(x); false { _ = y }
---
if send(x) { } else { }
---
switch y := x; y {;; case 1:;; };; y = 2
---
switch send(x) { }
---
switch x {;; case 1:;; send(x);; }
---
select {;; case v := <-done:;; _ = v;; }
---
for i := 0; total < 3; total++ { _ = i }
---
y := 1;; y, total = 2, 3
---
p := 1;; for p = range m { };; total = p
---
out, y := nil, 1;; _ = y;; out = problem
---
y := 1;; y, out := 2, nil;; out = problem;; _ = y
---
y := 0;; y = x;; return y
---
y := 0;; y++;; return y
---
y, z := 0, 1;; return z, y
---
y := x;; return y
---
y := 0;; {;; y := 1;; return y;; }
---
for y := range m { return y }
---
return total
---
var y int;; for y = range m { };; return y
"""


def _go(tmp_path, text):
    pytest.importorskip("tree_sitter_go")
    from slop_detector.languages.idle_code import idle_places as places

    path = tmp_path / "a.go"
    path.write_bytes(text.encode())
    return places(path, hashlib.sha256(text.encode()).hexdigest(), "go")


GO = "package a\n\nfunc F(x int, m map[int]int) (out error) {\n%s\n}\n"


def test_go(tmp_path):
    def idle(body):
        return "F" in _go(tmp_path, GO % body.replace(";; ", "\n"))[0]

    assert [b for b in _cases(GO_NOTHING) if not idle(b)] == []
    assert [b for b in _cases(GO_SOMETHING) if idle(b)] == []


@pytest.mark.parametrize(
    "body, dropped",
    [
        ("_ = send(x)", [[4, "send"]]),
        ("n, _ := s.send(x)\nuse(n)", [[4, "s.send"], [5, "use"]]),
        ("_, n := send(x)\nreturn n", []),
        ("var _ = send(x)", [[4, "send"]]),
        ("send(x)", [[4, "send"]]),
        ("defer send(x)", [[4, "send"]]),
        ("go send(x)", [[4, "send"]]),
        ("err := send(x)\n_ = err", [[5, "send"]]),
        ("err := send(x)\nerr = keep(x)\n_ = err", [[6, "keep"]]),
        ("err := send(x)\nreturn err", []),
        ("_ = x", []),
        ("if err := send(x); err != nil {\n}", [[4, "send"]]),
        ("err := send(x)\nif err != nil {\n}", [[5, "send"]]),
        ("err := send(x)\nif nil != err {\n}", [[5, "send"]]),
        ("err := send(x)\nif err != nil {\n} else {\nuse(x)\n}", [[7, "use"]]),
        ("err := send(x)\nif err != nil {\nreturn err\n}", []),
        ("err := send(x)\nif err != nil {\nlog(err)\n}", [[6, "log"]]),
        ("n := send(x)\nif n > 0 {\n}", []),
        ("if m != nil {\n}", []),
        ("err := send(x)\nif err != nil {\n} else {\n}", [[5, "send"]]),
        ("err := send(x)\nif err != nil {\nreturn\n}", []),
        ("err := send(x)\nif err != nil {\nreturn nil\n}", []),
        ("for range m {\nif err := send(x); err != nil {\ncontinue\n}\n}", []),
        ("err := a(x)\nn, err := b(x)\n_ = err\nuse = n", [[6, "b"]]),
        ("err := a(x)\nL:\nn, err := b(x)\n_ = err\nuse = n", [[7, "b"]]),
        ("err := a(x)\nn, err := b(x)\nerr = c(x)\n_ = err\nuse = n", [[7, "c"]]),
        ("err := a(x)\n{\nerr := b(x)\n_ = err\n}\n_ = err", [[7, "b"], [9, "a"]]),
        ("f := func() {\nsend(x)\n}\nreturn f", []),
        ("var err error\nif err = send(x); err != nil {\n}", [[5, "send"]]),
        ("err := send(x)\nfor i := 0; err != nil; i++ {\nreturn err\n}", []),
        ("err := send(x)\nif x.err != nil {\n}", []),
    ],
)
def test_the_places_where_go_drops_an_error(tmp_path, body, dropped):
    assert _go(tmp_path, GO % body)[1]["F"] == dropped


@pytest.mark.parametrize(
    "text, line",
    [
        ("func F() {\nv := 1\n_ = @v\n}", 3),
        ("func F(v int) {\n_ = @v\n}", 2),
        ("func F(v int, w [@v]int) {\n}", None),  # a parameter is declared for the body
        ("func F() {\n_ = @v\nv := 1\n}", None),
        ("func F() {\nw := 1\nw, v := 2, 3\n_ = @v\n}", 4),
        ("func F() {\nv := 1\nw, v := 2, 3\n_ = @v\n}", 3),
        ("func F() {\nL:\nv := 1\nv, w := 2, 3\n_ = @v\n}", 4),
        ("func F() {\nv := 1\nL:\nv, w := 2, 3\n_ = @v\n}", 3),
        ("func F() {\nvar (\nv = 1\nw = @v\n)\n}", 4),
        ("func F(x any) {\nv := x\nswitch v := @v.(type) {\n}\n}", 3),
        ("func F(v any) {\nswitch v := v.(type) {\ncase int:\n_ = @v\n}\n}", 3),
        ("func F() {\nfor v := 0; ; {\n_ = @v\n}\n}", 3),
        ("func F() {\nfor v := 0; @v < 3; {\n}\n}", 3),
        ("func F() {\nfor v := range m {\n_ = @v\n}\n}", 3),
        ("func F() {\nif v := 1; true {\n_ = @v\n}\n}", 3),
        ("func F() {\nselect {\ncase v := <-c:\n_ = @v\n}\n}", 4),
        ("var (\nv = 1\nF = func() {\n@v = 2\n}\n)", None),  # a name of the package
    ],
)
def test_the_declaration_a_go_name_means(text, line):
    pytest.importorskip("tree_sitter_go")
    from slop_detector.languages import go_ast, go_symbols

    raw = f"package a\n{text}\n".encode()
    at = raw.index(b"@")
    raw = raw.replace(b"@", b"")
    root = go_symbols.parse(None, raw.decode())
    name = root.descendant_for_byte_range(at, at + 1)
    found = go_ast.declaration(name, "v")
    assert (found.start_point[0] + 1 if found is not None else None) == line


def test_a_go_function_without_a_body_is_not_called_idle(tmp_path):
    assert _go(tmp_path, "package a\n\nfunc F(x int)\n") == ({}, {"F": []})


def test_a_go_parameter_type_does_not_act(tmp_path):
    assert "F" in _go(tmp_path, "package a\n\nfunc F(x [len(k)]int) {\n}\n")[0]


def test_a_file_that_changed_since_has_no_names(tmp_path):
    pytest.importorskip("tree_sitter_go")
    from slop_detector.languages.idle_code import idle_places as places

    (tmp_path / "a.go").write_text(GO % "", encoding="utf-8")
    assert places(tmp_path / "a.go", "0" * 64, "go") is None


def test_the_lines_and_names_of_go_and_js(tmp_path):
    methods = "package a\n\nfunc (s *S) A() {\n}\n\nfunc B() {\n\tsend(1)\n}\n"
    assert _go(tmp_path, methods) == ({"S.A": [[3, 4]]}, {"S.A": [], "B": [[7, "send"]]})


# --- one table for the four languages, and every kind of statement ---------------------------

ONE_JS = [
    ("nothing", "debugger;"),
    ("nothing", "with (a) {}"),
    ("something", "with (a) { send(b); }"),
    ("nothing", "(() => {})();"),
    ("nothing", "(function () { let z = 1; z = 2; })();"),
    ("nothing", "let r; (() => { r = 1; })();"),
    ("nothing", "(() => 5)();"),
    ("nothing", "(async () => {})();"),
    ("something", "(() => { send(a); })();"),
    ("something", "(() => { total = 1; })();"),
    ("something", "(() => {})(send(a));"),
    ("something", "(() => { throw a; })();"),
    ("something", "let r = null; (() => { r = 5; })(); return r;"),
    ("something", "return (() => 5)();"),
    ("something", "noop();"),
    ("nothing", "return a ? null : undefined;"),
    ("nothing", "return (a, null);"),
    ("nothing", "return null || undefined;"),
    ("something", "return a || null;"),
    ("something", "return a ? b : null;"),
    ("something", "return (send(a), null);"),
    ("nothing", "return; send(a);"),
    ("nothing", "return; q: send(a);"),
    ("something", "debugger; send(a);"),
]
ONE_TS = [
    ("nothing", "declare const q: any;"),
    ("nothing", "type T = string;"),
    ("nothing", "interface I {}"),
]
ONE_GO = [
    ("nothing", "defer func() {}()"),
    ("nothing", "go func() {}()"),
    ("nothing", "func() {}()"),
    ("nothing", "(func() {})()"),
    ("nothing", "y := 1\nfunc() { y = 2 }()"),
    ("nothing", "select {\ndefault:\n}"),
    ("nothing", "goto end"),
    ("nothing", "goto end\nend:"),
    ("nothing", "goto end\nsend(x)\nend:"),
    ("nothing", "func() int { return 5 }()"),
    ("something", "defer func() { recover() }()"),
    ("something", "go func() { send(x) }()"),
    ("something", "defer send(x)"),
    ("something", "func() { total = 1 }()"),
    ("something", "select {}"),
    ("something", "select {\ncase <-done:\n}"),
    ("something", "select {\ncase out <- x:\n}"),
    ("something", "select {\ndefault:\nsend(x)\n}"),
    ("something", "goto end\nend:\nsend(x)"),
    ("something", "if x > 1 {\ngoto end\n}\nreturn\nend:\nsend(x)"),
    ("something", "out <- x"),
    ("something", "func() { panic(x) }()"),
]
ONE_PY = [
    ("nothing", "(lambda: None)()"),
    ("nothing", "(lambda: 5)()"),
    ("something", "(lambda: send(a))()"),
    ("something", "(lambda b: None)(send(a))"),
    ("nothing", "return None if a else None"),
    ("something", "return a if b else None"),
    ("nothing", "return None or None"),
    ("something", "return a or None"),
    ("something", "raise ValueError"),
    ("something", "return (lambda: 5)()"),
    ("something", "noop()"),
]


def _rows(table):
    return pytest.mark.parametrize("answer, body", table)


@pytest.mark.parametrize("suffix", ["js", "ts"])
@_rows(ONE_JS)
def test_the_table_in_js_and_ts(tmp_path, answer, body, suffix):
    text = f"async function f(a, b) {{ {body}\n}}\n"
    assert _js(tmp_path, text, suffix) is (answer == "nothing")


@_rows(ONE_TS)
def test_the_table_in_ts(tmp_path, answer, body):
    text = f"async function f(a, b) {{ {body}\n}}\n"
    assert _js(tmp_path, text, "ts") is (answer == "nothing")


@_rows(ONE_GO)
def test_the_table_in_go(tmp_path, answer, body):
    found = _go(tmp_path, f"package a\n\nfunc F(x int) {{\n{body}\n}}\n")
    assert ("F" in found[0]) is (answer == "nothing")


@_rows(ONE_PY)
def test_the_table_in_python(answer, body):
    node = ast.parse(f"def f(a, b):\n    {body}\n").body[0]
    assert does_nothing(node) is (answer == "nothing")


def _tokens(node):
    if not node.children or "string" in node.type or node.type == "regex":
        return [node.start_byte] if node.end_byte > node.start_byte else []
    return [at for child in node.children for at in _tokens(child)]


def _changed_by_a_comment(suffix, text):
    """The texts whose answer is not that of `text`, one for each token of it that a comment
    is put before."""
    from slop_detector.languages import go_symbols, idle_code, js_symbols
    from slop_detector.service.effect_check import UnreadError

    language, symbols = ("go", go_symbols) if suffix == "go" else ("javascript", js_symbols)

    def read(data):
        root = symbols.parse(Path(f"a.{suffix}"), data.decode())
        try:
            idle, silent = idle_code._places(root, language)
        except UnreadError:
            return None
        names = {name.split("[")[0] for name in idle}  # the name of `[key()]() {}` is its text
        return names, [what for places in silent.values() for _, what in places]

    data = text.encode()
    root = symbols.parse(Path(f"a.{suffix}"), text)
    if root is None:  # tree-sitter-javascript 0.23 cannot read `using`
        return []
    given = [data[:at] + b"/* c */ " + data[at:] for at in _tokens(root)]
    assert given
    return [d.decode() for d in given if read(d) != read(data)]


COMMENTED_JS = [
    "return (send(a));",
    "return (null);",
    "return (send(a), null);",
    "using r = (open(a));",
    "using r = (null);",
]


@pytest.mark.parametrize(
    "answer, body",
    [
        ("nothing", "if ((false as any)) { send(a); }"),
        ("nothing", "while (false!) { send(a); }"),
        ("nothing", "for (; (false as any); ) { send(a); }"),
        ("nothing", "(a as any) = 1;"),
        ("nothing", "a! = 1;"),
        ("nothing", "((() => {}) as any)();"),
        ("nothing", "return ((null as any)!);"),
        ("something", "if ((true as any)) { send(a); }"),
        ("something", "(total as any) = 1;"),
        ("something", "((() => { send(a); }) as any)();"),
        ("something", "return (a as any);"),
        ("something", "let r: any = null; (r as any) = a; return r;"),
    ],
)
def test_what_is_around_a_value_is_not_the_value(tmp_path, answer, body):
    text = f"let total = 0;\nasync function f(a, b) {{ {body} }}\n"
    assert _js(tmp_path, text, "ts") is (answer == "nothing")


def test_a_go_variable_in_parentheses_is_the_variable(tmp_path):
    rows = [
        ("y := 0\n(y) = x\nreturn y", False),
        ("y := 0\n(y)++\nreturn y", False),
        ("(send)(x)", False),
        ("(send[int])(x)", False),
        ("y := 0\n(y) = 0\n_ = y", True),
    ]
    for body, idle in rows:
        found = _go(tmp_path, f"package a\n\nfunc F(x int) int {{\n{body}\n}}\n")
        assert ("F" in found[0]) is idle, body


@pytest.mark.parametrize("suffix", ["js", "ts"])
def test_a_comment_between_two_tokens_changes_no_answer_in_js(suffix):
    for name in ("tree_sitter_typescript", "tree_sitter_javascript"):
        pytest.importorskip(name)
    bodies = COMMENTED_JS + [body for _, body in ONE_JS]
    bodies += _cases(JS_NOTHING) + _cases(JS_SOMETHING)
    for body in bodies:
        text = f"async function f(a, b) {{ {body}\n}}\n"
        assert _changed_by_a_comment(suffix, text) == []


def test_a_comment_between_two_tokens_changes_no_answer_in_go():
    pytest.importorskip("tree_sitter_go")
    texts = [GO % b.replace(";; ", "\n") for b in _cases(GO_NOTHING) + _cases(GO_SOMETHING)]
    for text in texts + [GO % body for _, body in ONE_GO]:
        assert _changed_by_a_comment("go", text) == []


# in a grammar, but never a statement of a function
ELSEWHERE = {
    "import_statement",
    "export_statement",
    "import_declaration",
    "field_declaration",
    "parameter_declaration",
    "type_parameter_declaration",
    "variadic_parameter_declaration",
}


@pytest.mark.parametrize("name", ["javascript", "typescript", "tsx", "go"])
def test_every_kind_of_statement_of_a_grammar_is_read(name):
    """A kind the check does not know is held, never accepted; a grammar that brings a new
    one shows it here."""
    tree_sitter = pytest.importorskip("tree_sitter")
    module = "typescript" if name == "tsx" else name
    grammar = pytest.importorskip(f"tree_sitter_{module}")
    given = getattr(grammar, "language" if module == name != "typescript" else f"language_{name}")
    language = tree_sitter.Language(given())
    from slop_detector.languages import idle_code as code

    kinds = {
        language.node_kind_for_id(n)
        for n in range(language.node_kind_count)
        if language.node_kind_is_named(n) and language.node_kind_is_visible(n)
    }
    kinds = {k for k in kinds if k.endswith(("_statement", "_declaration", "_case"))}
    known = code._FUNCTIONS | code._NOTHING | code._DOES | code._EXPRESSIONS | code._CONTAINERS
    assert len(kinds) > 20
    assert kinds - known - code._LEAVES - {"using_declaration"} - ELSEWHERE == set()


def test_a_kind_of_statement_that_is_not_known_is_not_an_answer(tmp_path, monkeypatch):
    """`debugger` stands for a statement a later grammar brings."""
    for name in ("tree_sitter_typescript", "tree_sitter_javascript"):
        pytest.importorskip(name)
    from slop_detector.languages import idle_code as code

    monkeypatch.setattr(code, "_NOTHING", frozenset())

    def places(body):
        text = f"function f(a) {{ {body} }}\n".encode()
        (tmp_path / "a.js").write_bytes(text)
        return code.idle_places(tmp_path / "a.js", hashlib.sha256(text).hexdigest(), "javascript")

    assert places("debugger;") is None
    assert places("try { a; } catch (e) { debugger; } send(a);") is None
    assert places("debugger; send(a);") == ({}, {})
    assert places("a;") == ({"f": [[1, 1]]}, {})


def test_a_name_set_in_a_with_is_not_an_answer(tmp_path):
    """`b` is a property of `a` or the variable: the file does not say which."""
    for name in ("tree_sitter_typescript", "tree_sitter_javascript"):
        pytest.importorskip(name)
    from slop_detector.languages.idle_code import idle_places as places

    text = b"function f(a) { let b; with (a) { b = 1; } }\n"
    (tmp_path / "a.js").write_bytes(text)
    assert places(tmp_path / "a.js", hashlib.sha256(text).hexdigest(), "javascript") is None


PY_KINDS = {
    "FunctionDef": "def g(): ...",
    "AsyncFunctionDef": "async def g(): ...",
    "ClassDef": "class G: ...",
    "Return": "return",
    "Delete": "del a",
    "Assign": "b = a",
    "AugAssign": "a += 1",
    "AnnAssign": "b: int = 1",
    "For": "for b in a: pass",
    "AsyncFor": "async for b in a: pass",
    "While": "while a: pass",
    "If": "if a: pass",
    "With": "with a: pass",
    "AsyncWith": "async with a: pass",
    "Raise": "raise a",
    "Try": "try: pass\n    finally: pass",
    "Assert": "assert 1",
    "Import": "import os",
    "ImportFrom": "from os import path",
    "Global": "global b",
    "Nonlocal": "nonlocal b",
    "Expr": "a",
    "Pass": "pass",
    "Break": "break",
    "Continue": "continue",
    "Match": "match a:\n        case _: pass",
    "TryStar": "try: pass\n    except* a: pass",
    "TypeAlias": "type X = int",
}


def test_every_kind_of_python_statement_is_read():
    from slop_detector.service.effect_check import _Reader

    kinds = {k for k, v in vars(ast).items() if isinstance(v, type) and issubclass(v, ast.stmt)}
    assert kinds - {"stmt"} <= set(PY_KINDS)
    for kind in sorted(kinds - {"stmt"}):
        stmt = ast.parse(f"async def f(a):\n    {PY_KINDS[kind]}\n").body[0].body[0]
        assert type(stmt).__name__ == kind
        reader = _Reader(set(), set())
        assert reader._idle_statement(stmt) is (kind != "Raise"), kind
        assert not reader.unread, kind


def test_a_kind_of_python_statement_that_is_not_known_is_not_an_answer():
    from slop_detector.service.effect_check import UnreadError

    class Later(ast.stmt):
        _fields = ("value",)

    node = ast.parse("def f(a):\n    pass\n").body[0]
    node.body = [Later(value=ast.parse("a").body[0].value)]
    with pytest.raises(UnreadError):
        does_nothing(node)
    node.body.append(ast.parse("send(a)").body[0])
    assert not does_nothing(node)


def test_the_condition_a_rule_reads_is_the_value():
    for name in ("tree_sitter_typescript", "tree_sitter_javascript"):
        pytest.importorskip(name)
    from slop_detector.languages import js_symbols
    from slop_detector.languages.js_rule_failure import _condition

    for given in ("false", "(false)", "/* off */ false", "(/* off */ false)"):
        root = js_symbols.parse(Path("a.js"), f"if ({given}) {{}}\n")
        assert _condition(root.named_children[0]) == "false", given
