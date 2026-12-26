"""Placeholder code detectors."""

from __future__ import annotations

import ast
import re
from typing import List, Optional, Union

from slop_detector.ast_index import methods_of, raises_not_implemented, source_lines
from slop_detector.patterns.base import ASTPattern, Axis, Issue, RegexPattern, Severity
from slop_detector.patterns.declared_intent import (
    _TIME_LIMITED,
    DeclaredIntent,
    _first_sentence,
    _says_placeholder,
    declared_intent,
    is_declared_body,
)

# ---------------------------------------------------------------------------
# Module-level helpers — shared by multiple pattern classes
# ---------------------------------------------------------------------------


def _strip_docstring(body: List[ast.stmt]) -> List[ast.stmt]:
    """Return body with leading docstring node removed."""
    return [
        n
        for n in body
        if not (
            isinstance(n, ast.Expr)
            and isinstance(n.value, ast.Constant)
            and isinstance(n.value.value, str)
        )
    ]


def _has_abstractmethod(node: Union[ast.FunctionDef, ast.AsyncFunctionDef]) -> bool:
    """Return True if the function has an @abstractmethod decorator."""
    return any(
        (d.id if isinstance(d, ast.Name) else d.attr if isinstance(d, ast.Attribute) else "")
        == "abstractmethod"
        for d in node.decorator_list
    )


def _is_overload(node: Union[ast.FunctionDef, ast.AsyncFunctionDef]) -> bool:
    """Return True for a `typing.overload` signature (its `...` body is required).

    Only `@overload` and `@typing.overload` as written; DeclaredIntent.is_overload
    also knows the names the module imports it by.
    """
    for d in node.decorator_list:
        if isinstance(d, ast.Name) and d.id == "overload":
            return True
        if (
            isinstance(d, ast.Attribute)
            and d.attr == "overload"
            and isinstance(d.value, ast.Name)
            and d.value.id == "typing"
        ):
            return True
    return False


def _empty_container_repr(value: ast.expr) -> Optional[str]:
    """Return display string if value is an empty container literal, else None."""
    if isinstance(value, ast.List) and not value.elts:
        return "[]"
    if isinstance(value, ast.Dict) and not value.keys:
        return "{}"
    if isinstance(value, ast.Tuple) and not value.elts:
        return "()"
    if isinstance(value, ast.Set) and not value.elts:
        return "set()"
    return None


_LOGGER_NAMES = frozenset({"logger", "log", "logging", "_logger", "_log", "LOGGER", "LOG"})
_LOG_METHODS = frozenset(
    {"debug", "info", "warning", "warn", "error", "exception", "critical", "fatal", "log"}
)
# Calls a log argument may make without the log line doing work of its own.
_PURE_BUILTINS = frozenset(
    {"len", "str", "repr", "type", "round", "int", "float", "bool", "abs", "min", "max", "sum"}
)


def _is_log_call(call: ast.Call) -> bool:
    """`logger.info(...)`, `self.logger.debug(...)`, `logging.warning(...)` or `print(...)`."""
    func = call.func
    if isinstance(func, ast.Name):
        return func.id == "print"
    if not isinstance(func, ast.Attribute) or func.attr not in _LOG_METHODS:
        return False
    receiver = func.value
    if isinstance(receiver, ast.Name):
        return receiver.id in _LOGGER_NAMES
    return isinstance(receiver, ast.Attribute) and receiver.attr in _LOGGER_NAMES


def _is_cosmetic(stmt: ast.stmt, shadowed: frozenset = frozenset()) -> bool:
    """`pass`, or a log/print call whose arguments call nothing but pure builtins.

    `shadowed` names builtins the module rebinds; a call to one is not pure.
    """
    if isinstance(stmt, ast.Pass):
        return True
    if not (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call)):
        return False
    call = stmt.value
    if not _is_log_call(call):
        return False
    for arg in list(call.args) + [k.value for k in call.keywords]:
        for inner in ast.walk(arg):
            if isinstance(inner, ast.Call) and not (
                isinstance(inner.func, ast.Name)
                and inner.func.id in _PURE_BUILTINS
                and inner.func.id not in shadowed
            ):
                return False
    return True


def _final_return(body: List[ast.stmt], shadowed: frozenset = frozenset()) -> Optional[ast.Return]:
    """The last statement, when it is a `return` and everything before it is cosmetic."""
    if not body or not isinstance(body[-1], ast.Return):
        return None
    if not all(_is_cosmetic(stmt, shadowed) for stmt in body[:-1]):
        return None
    return body[-1]


def stub_raise(scope: ast.AST, shadowed: frozenset = frozenset()) -> Optional[ast.stmt]:
    """The `raise NotImplementedError` that stands for a whole function or module: nothing but a
    docstring and cosmetic lines comes before it. A raise that refuses one case of a
    function that works is code, not a placeholder; LDR reads it the same way."""
    body = _strip_docstring(getattr(scope, "body", []))
    if not body or not raises_not_implemented(body[-1]):
        return None
    if not all(_is_cosmetic(stmt, shadowed) for stmt in body[:-1]):
        return None
    return body[-1]


# Name parts saying the function exists to log: its log line is the work.
_LOGGING_JOB_WORDS = frozenset(
    {"log", "trace", "audit", "record", "report", "notify", "emit", "warn", "debug", "echo"}
)


def _logging_job(name: str) -> bool:
    """`trace`, `log_event`, `auditAccess`: the function's job is the log line."""
    parts = re.findall(r"[a-z]+", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name).lower())
    return any(part in _LOGGING_JOB_WORDS for part in parts)


# Text is several words or several lines (a prompt, a message, a template); a
# token or an acknowledgement ("ok", "SUCCESS", "mail sent") is shorter.
_TEXT_MIN_WORDS = 4

# Words that report work as done ("uploaded successfully", "Sync complete").
SUCCESS_CLAIM = re.compile(
    r"\b(ok|done|success\w*|succeeded|sent|saved|stored|written|updated|created|deleted|"
    r"uploaded|complete[d]?|synced|processed|finished)\b",
    re.I,
)


def _provides_text(node: Union[ast.FunctionDef, ast.AsyncFunctionDef], value: object) -> bool:
    """A function taking no input answers with text: the text is what it provides."""
    if not isinstance(value, str):
        return False
    args = node.args
    inputs = [
        a for a in args.posonlyargs + args.args + args.kwonlyargs if a.arg not in ("self", "cls")
    ]
    if inputs or args.vararg or args.kwarg:
        return False
    # A docstring that says the function reads current state ("Get the current
    # balance", "Check the status") promises a lookup; fixed text is not one.
    if _STATE_LOOKUP_DOC.search(_first_sentence(ast.get_docstring(node) or "")):
        return False
    return "\n" in value.strip() or len(value.split()) >= _TEXT_MIN_WORDS


# In the docstring's summary sentence: a lookup verb first ("Check the ...",
# "Fetch ...") or state that changes ("current", "status", "latest", "live").
# "Query context containing a UUID" names a fixture, not a lookup.
_STATE_LOOKUP_DOC = re.compile(
    r"^\s*(check\w*|fetch\w*|look ?up)\b|\b(current\w*|status|latest|live|real-?time)\b",
    re.I,
)


_FIXED_ANSWER_DOC = re.compile(
    r"\balways (returns?|answers?|gives?|yields?)\b"
    r"|\b(fixed|constant|static) (answer|value|result|response|string|text)\b"
    r"|\bthe only (supported|possible|valid)\b",
    re.I,
)


def _declares_fixed_answer(node: Union[ast.FunctionDef, ast.AsyncFunctionDef]) -> bool:
    """The docstring says the answer is fixed ("Always returns 'hubspot'"),
    without calling it a placeholder or limiting it in time ("for now")."""
    doc = ast.get_docstring(node) or ""
    if not doc or _says_placeholder(node) or _TIME_LIMITED.search(doc):
        return False
    return bool(_FIXED_ANSWER_DOC.search(doc))


def _declared_answer(node: Union[ast.FunctionDef, ast.AsyncFunctionDef], value: ast.expr) -> bool:
    """The constant is the function's answer: its docstring fixes it, or a
    function taking no input provides it as text. Text that reports success
    claims work was done, so neither declares it."""
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        if SUCCESS_CLAIM.search(value.value):
            return False
    if _declares_fixed_answer(node):
        return True
    return isinstance(value, ast.Constant) and _provides_text(node, value.value)


def _cosmetic_note(body: List[ast.stmt]) -> str:
    """' only logs (line 39) and' for a body with cosmetic statements, else ''."""
    lines = [stmt.lineno for stmt in body[:-1] if not isinstance(stmt, ast.Pass)]
    if not lines:
        return ""
    where = ", ".join(str(n) for n in lines)
    return f" only logs (line{'s' if len(lines) > 1 else ''} {where}) and"


def _has_optional_return(node: Union[ast.FunctionDef, ast.AsyncFunctionDef]) -> bool:
    """Return True if return annotation is Optional[T] or T | None."""
    ann = node.returns
    if ann is None:
        return False
    if isinstance(ann, ast.Subscript) and isinstance(ann.value, ast.Name):
        if ann.value.id == "Optional":
            return True
    if isinstance(ann, ast.BinOp):
        left, right = ann.left, ann.right
        if (isinstance(right, ast.Constant) and right.value is None) or (
            isinstance(left, ast.Constant) and left.value is None
        ):
            return True
    return False


def _is_placeholder_stmt(stmt: ast.stmt) -> bool:
    """Return True if a single statement is a recognised placeholder body."""
    if isinstance(stmt, ast.Pass):
        return True
    if isinstance(stmt, ast.Raise):
        return True
    if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
        return stmt.value.value is ...
    if isinstance(stmt, ast.Return):
        # return None / return <constant>
        if stmt.value is None or isinstance(stmt.value, ast.Constant):
            return True
        # return self / return cls  (method-chaining stub)
        if isinstance(stmt.value, ast.Name) and stmt.value.id in ("self", "cls"):
            return True
        # return empty container
        if _empty_container_repr(stmt.value) is not None:
            return True
    return False


# Enum members and flags that say an operation succeeded.
_SUCCESS_MEMBERS = frozenset(
    {"HEALTHY", "OK", "SUCCESS", "SUCCEEDED", "PASSED", "READY", "CONNECTED"}
)
_PLACEHOLDER_WORDS = ("placeholder", "simulated", "stub", "dummy", "fake")


def _attribute_root(node: ast.expr) -> Optional[str]:
    """`Health.HEALTHY` -> 'Health'; None when the chain is not names and attributes."""
    while isinstance(node, ast.Attribute):
        node = node.value
    return node.id if isinstance(node, ast.Name) else None


def _literal_argument(node: ast.expr, parameters: frozenset) -> bool:
    """A literal, an enum-style constant, or an f-string whose fields are literals or
    parameters (a parameter elsewhere would make the value depend on the input)."""
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.UnaryOp) and isinstance(node.operand, ast.Constant):
        return True
    if isinstance(node, ast.Attribute):
        root = _attribute_root(node)
        return root is not None and root not in parameters and root not in ("self", "cls")
    if isinstance(node, ast.JoinedStr):
        for part in node.values:
            value = part.value if isinstance(part, ast.FormattedValue) else part
            if isinstance(value, ast.Constant):
                continue
            if isinstance(value, ast.Name) and value.id in parameters:
                continue
            return False
        return True
    return False


# A keyword True marks success only under one of these names (`verbose=True` does not).
_SUCCESS_KEYWORDS = frozenset(
    {"ok", "success", "succeeded", "passed", "ready", "connected", "healthy", "available"}
)


def _success_mark(node: ast.expr, keyword: Optional[str] = None) -> Optional[str]:
    if isinstance(node, ast.Constant) and node.value is True:
        if keyword is None or keyword.lower() in _SUCCESS_KEYWORDS:
            return "True" if keyword is None else f"{keyword}=True"
        return None
    if isinstance(node, ast.Attribute) and node.attr.upper() in _SUCCESS_MEMBERS:
        root = _attribute_root(node)
        return f"{root}.{node.attr}" if root else node.attr
    return None


def constant_success_marks(value: ast.expr, parameters: frozenset) -> List[str]:
    """The success marks of a constructed report (`SendResult(ok=True)`,
    `Report('ssh', Health.HEALTHY)`): the callee is a class, every argument is
    a literal (an f-string may use `parameters`), and at least one marks
    success. Empty for anything else, a method such as `var.set(True)` too."""
    if not isinstance(value, ast.Call):
        return []
    callee_name = value.func.attr if isinstance(value.func, ast.Attribute) else ""
    callee_name = callee_name or getattr(value.func, "id", "")
    if not callee_name[:1].isupper():
        return []
    arguments = list(value.args) + [k.value for k in value.keywords]
    if not arguments or not all(_literal_argument(a, parameters) for a in arguments):
        return []
    marked = [_success_mark(a) for a in value.args]
    marked += [_success_mark(k.value, k.arg) for k in value.keywords]
    return [m for m in marked if m]


def _constant_success_report(value: ast.expr, function, content: str) -> Optional[str]:
    """`Report('ssh', True, f'placeholder for {target}')` -> "Report(... True ...)".

    A call whose every argument is a literal and one of them marks success
    (True, or a member such as HEALTHY): the result is the same whatever
    happened, and it says the work succeeded.
    """
    args = function.args
    parameters = frozenset(a.arg for a in args.posonlyargs + args.args + args.kwonlyargs)
    marks = constant_success_marks(value, parameters)
    if not marks or not isinstance(value, ast.Call):
        return None
    arguments = list(value.args) + [k.value for k in value.keywords]
    callee = _exception_type_text(value.func, content) or "a constructor"
    shown = f"{callee}(... {marks[0]} ...)"
    texts = [
        s.value
        for a in arguments
        for s in ast.walk(a)
        if isinstance(s, ast.Constant) and isinstance(s.value, str)
    ]
    word = next((w for t in texts for w in _PLACEHOLDER_WORDS if w in t.lower()), None)
    return f"{shown}, whose text says '{word}'" if word else shown


def _exception_type_text(node: ast.expr, content: str) -> Optional[str]:
    """Text of an except clause's type without ast.unparse (3.9+; CI runs 3.8).

    Names, dotted names and tuples of them are written as ast.unparse writes
    them; any other expression uses its source text on one line. None when
    neither is available, so a message never names an invented type.
    """
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _exception_type_text(node.value, content)
        return f"{base}.{node.attr}" if base else None
    if isinstance(node, ast.Tuple):
        parts = [_exception_type_text(elt, content) for elt in node.elts]
        texts = [part for part in parts if part]
        if len(texts) < len(parts):
            return None
        return f"({texts[0]},)" if len(texts) == 1 else "(" + ", ".join(texts) + ")"
    segment = ast.get_source_segment(content, node)
    return " ".join(segment.split()) if segment else None


class _IntentAwarePattern(ASTPattern):
    """A placeholder pattern that reads the module's declared intent once per tree."""

    _intent: Optional[DeclaredIntent] = None

    def check(self, tree: ast.AST, file, content) -> List[Issue]:
        self._intent = declared_intent(tree)
        if self._intent.source_lines is None and isinstance(content, str):
            self._intent.source_lines = source_lines(content)
        try:
            return super().check(tree, file, content)
        finally:
            self._intent = None

    def _declared(self, node, stmt: ast.stmt) -> bool:
        return self._intent is not None and is_declared_body(self._intent, node, stmt)

    def _overload(self, node) -> bool:
        return _is_overload(node) or (self._intent is not None and self._intent.is_overload(node))

    def _registered(self, node) -> bool:
        return self._intent is not None and self._intent.is_registered_by_value(node)

    def _shadowed(self) -> frozenset:
        """Pure builtins the module rebinds (an import, def or assignment of `len`)."""
        if self._intent is None:
            return frozenset()
        return frozenset(_PURE_BUILTINS & self._intent.module_bindings)


class PassPlaceholderPattern(_IntentAwarePattern):
    """Detect functions with only pass statement."""

    id = "pass_placeholder"
    severity = Severity.HIGH
    axis = Axis.QUALITY
    message = "Empty function with only pass - placeholder not implemented"

    def check_node(self, node: ast.AST, file, content) -> Optional[Issue]:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return None
        if _has_abstractmethod(node):
            return None
        body = _strip_docstring(node.body)
        # An empty __init__ has nothing to set up; it promises nothing.
        if node.name == "__init__":
            return None
        if len(body) == 1 and isinstance(body[0], ast.Pass) and not self._declared(node, body[0]):
            return self.create_issue_from_node(
                node, file, suggestion="Implement the function or remove it"
            )
        return None


class TodoCommentPattern(RegexPattern):
    """Detect TODO comments."""

    id = "todo_comment"
    severity = Severity.MEDIUM
    axis = Axis.NOISE
    message = "TODO comment - incomplete implementation"
    pattern = r"#\s*" + "TODO"

    def create_issue(self, file, line, column=0, code=None, message=None, suggestion=None):
        return super().create_issue(
            file,
            line,
            column,
            code,
            message or self.message,
            suggestion
            or "Complete the TODO. If the work is tracked elsewhere, replace the TODO with the "
            "reference: a TODO with a ticket number is still a TODO.",
        )


class FixmeCommentPattern(RegexPattern):
    """Detect FIXME comments."""

    id = "fixme_comment"
    severity = Severity.MEDIUM
    axis = Axis.NOISE
    message = "FIXME comment - known issue not addressed"
    pattern = r"#\s*" + "FIXME"

    def create_issue(self, file, line, column=0, code=None, message=None, suggestion=None):
        return super().create_issue(
            file,
            line,
            column,
            code,
            message or self.message,
            suggestion or "Fix the issue or create a ticket",
        )


class XXXCommentPattern(RegexPattern):
    """Detect XXX comments."""

    id = "xxx_comment"
    severity = Severity.LOW
    axis = Axis.NOISE
    message = "XXX comment - potential code smell"
    pattern = r"#\s*" + "XXX"


class HackCommentPattern(RegexPattern):
    """Detect HACK comments."""

    id = "hack_comment"
    severity = Severity.HIGH
    axis = Axis.STYLE
    message = "HACK comment - technical debt indicator"
    pattern = r"#\s*" + "HACK"

    def create_issue(self, file, line, column=0, code=None, message=None, suggestion=None):
        return super().create_issue(
            file,
            line,
            column,
            code,
            message or self.message,
            suggestion or "Refactor the hacky solution properly",
        )


class EllipsisPlaceholderPattern(_IntentAwarePattern):
    """Detect functions with only ellipsis (...)."""

    id = "ellipsis_placeholder"
    severity = Severity.HIGH
    axis = Axis.QUALITY
    message = "Empty function with only ... - placeholder not implemented"

    def check_node(self, node: ast.AST, file, content) -> Optional[Issue]:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return None
        if _has_abstractmethod(node) or self._overload(node):
            return None
        body = _strip_docstring(node.body)
        if len(body) == 1 and not self._declared(node, body[0]):
            stmt = body[0]
            if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
                if stmt.value.value is ...:
                    return self.create_issue_from_node(
                        node, file, suggestion="Implement the function or remove it"
                    )
        return None


class NotImplementedPattern(_IntentAwarePattern):
    """Detect functions that raise NotImplementedError.

    Skips @abstractmethod decorated methods — raise NotImplementedError in an
    ABC interface is the correct Python pattern, not a placeholder. Print or
    log lines in front of the raise do not make it an implementation
    (`print("authorize", args); raise NotImplementedError()`).
    """

    id = "not_implemented"
    severity = Severity.HIGH
    axis = Axis.QUALITY
    message = "Function raises NotImplementedError - placeholder not implemented"

    def check_node(self, node: ast.AST, file, content) -> Optional[Issue]:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return None
        if _has_abstractmethod(node):
            return None
        raised = stub_raise(node, self._shadowed())
        if raised is None or self._declared(node, raised):
            return None
        note = _cosmetic_note(_strip_docstring(node.body))
        return self.create_issue_from_node(
            node,
            file,
            message=(
                f"Function '{node.name}'{note} raises NotImplementedError"
                " - placeholder not implemented"
                if note
                else None
            ),
            suggestion="Implement the function or use ABC if intentional",
        )


class EmptyExceptPattern(ASTPattern):
    """Detect empty typed exception handlers (except SomeError: pass).

    Severity depends on the exception type caught:
    - 'except ImportError: pass'    -> LOW      (optional dependency guard pattern)
    - 'except SomeTypedExc: pass'   -> MEDIUM   (intentional but undocumented)
    A bare 'except: pass' is bare_except's finding (one finding per defect).
    """

    id = "empty_except"
    severity = Severity.MEDIUM
    axis = Axis.QUALITY
    message = "Empty exception handler - errors silently ignored"

    # Exception types that indicate optional-dependency guard pattern
    _IMPORT_GUARD_NAMES: frozenset = frozenset({"ImportError", "ModuleNotFoundError"})

    def check_node(self, node: ast.AST, file, content) -> Optional[Issue]:
        if not isinstance(node, ast.ExceptHandler):
            return None
        if not (len(node.body) == 1 and isinstance(node.body[0], ast.Pass)):
            return None

        exc_node = node.type

        if exc_node is None:
            # A bare handler is bare_except's finding (it says when the handler
            # only passes); reporting it here counted one defect twice.
            return None

        # Check for optional dependency guard: except ImportError / ModuleNotFoundError
        exc_names: set[str] = set()
        if isinstance(exc_node, ast.Name):
            exc_names.add(exc_node.id)
        elif isinstance(exc_node, ast.Tuple):
            for elt in exc_node.elts:
                if isinstance(elt, ast.Name):
                    exc_names.add(elt.id)

        exc_type_str = _exception_type_text(exc_node, content)

        if exc_names and exc_names.issubset(self._IMPORT_GUARD_NAMES):
            # Optional dependency guard — common and legitimate pattern
            return self.create_issue(
                file=file,
                line=getattr(node, "lineno", 0),
                column=getattr(node, "col_offset", 0),
                message=(
                    f"'except {exc_type_str}: pass' — optional dependency guard; "
                    f"verify this is intentional"
                    if exc_type_str
                    else "Empty optional dependency guard; verify this is intentional"
                ),
                suggestion=(
                    "Bind the fallback in the handler (for example `yaml = None`) so the code "
                    "can test for the optional package. A comment alone does not resolve "
                    "this finding."
                ),
                severity_override=Severity.LOW,
            )

        # Typed except with pass — intentional but undocumented silence
        return self.create_issue(
            file=file,
            line=getattr(node, "lineno", 0),
            column=getattr(node, "col_offset", 0),
            message=(
                f"Empty handler for '{exc_type_str}' silently discards the exception"
                if exc_type_str
                else "Empty handler silently discards the exception"
            ),
            suggestion=(
                "Log the failure (logger.warning or logger.exception), re-raise it, or "
                "return a value the caller can tell is a failure. A comment alone does "
                "not resolve this finding; if the silence is correct, say why in the review."
            ),
            severity_override=Severity.MEDIUM,
        )


class ReturnNonePlaceholderPattern(_IntentAwarePattern):
    """Detect functions that only return None."""

    id = "return_none_placeholder"
    severity = Severity.MEDIUM
    axis = Axis.QUALITY
    message = "Function only returns None - likely placeholder"

    def check_node(self, node: ast.AST, file, content) -> Optional[Issue]:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return None
        if node.name.startswith("__") and node.name.endswith("__"):
            return None
        if _has_abstractmethod(node):
            return None
        if _has_optional_return(node):
            return None
        body = _strip_docstring(node.body)
        if len(body) == 1 and isinstance(body[0], ast.Return) and not self._declared(node, body[0]):
            ret = body[0]
            if ret.value is None or (
                isinstance(ret.value, ast.Constant) and ret.value.value is None
            ):
                return self.create_issue_from_node(
                    node,
                    file,
                    suggestion=(
                        "Implement the function, or remove it with its callers. A docstring "
                        "or comment alone does not resolve this finding; if the no-op is "
                        "intended, say why in the review."
                    ),
                )
        return None


class ReturnConstantStubPattern(_IntentAwarePattern):
    """Detect functions whose body is a return <constant>, after nothing but logging.

    Statements in front of the return that only log, print or pass do not make
    it an implementation (`logger.debug(...); return 0.0` is still a stub).

    Targets the adversarial ldr_gaming/stub_with_real_structure evasion:
    20 one-liner functions each returning a literal constant score high on LDR
    but carry zero semantic value.

    Excluded:
    - Dunder methods (__len__, __bool__, __hash__ etc. legitimately return constants)
    - @abstractmethod decorated functions
    - return None (covered by ReturnNonePlaceholderPattern)
    """

    id = "return_constant_stub"
    severity = Severity.HIGH
    axis = Axis.QUALITY
    message = "Function body is a single return <constant> - likely stub"

    _DUNDER_CONSTANT_OK = frozenset(
        {
            "__len__",
            "__bool__",
            "__hash__",
            "__sizeof__",
            "__index__",
            "__int__",
            "__float__",
            "__complex__",
            "__str__",
            "__repr__",
            "__bytes__",
            "__format__",
        }
    )

    def check_node(self, node: ast.AST, file, content) -> Optional[Issue]:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return None

        # Skip dunder methods that legitimately return constants (and the async __aexit__)
        if node.name in self._DUNDER_CONSTANT_OK or node.name in ("__exit__", "__aexit__"):
            return None

        # Skip @abstractmethod
        decorators = [
            (d.id if isinstance(d, ast.Name) else d.attr if isinstance(d, ast.Attribute) else "")
            for d in node.decorator_list
        ]
        if "abstractmethod" in decorators:
            return None

        body = _strip_docstring(node.body)
        final = _final_return(body, self._shadowed())
        if final is None or self._declared(node, final):
            return None
        # Logging in front of the constant does not make it an implementation,
        # unless the function is a callback the module hands over by value: then
        # the log line is the handler's action and the constant its answer.
        note = _cosmetic_note(body)
        if note and (self._registered(node) or _logging_job(node.name)):
            return None

        ret_val = final.value

        # return None is handled by ReturnNonePlaceholderPattern — skip
        if ret_val is None:
            return None
        if isinstance(ret_val, ast.Constant) and ret_val.value is None:
            return None
        if _declared_answer(node, ret_val):
            return None

        # return <non-None constant>  (int, str, bool, float, bytes, ...)
        if isinstance(ret_val, ast.Constant):
            val_repr = repr(ret_val.value)[:40]
            return self.create_issue_from_node(
                node,
                file,
                message=f"Function '{node.name}'{note} returns constant {val_repr} - likely stub",
                suggestion="Implement meaningful logic or remove the function",
            )

        # return <empty container>  ([], {}, (), set())
        container = _empty_container_repr(ret_val)
        if container is not None:
            return self.create_issue_from_node(
                node,
                file,
                message=f"Function '{node.name}'{note} returns empty {container} - likely stub",
                suggestion="Implement meaningful logic or remove the function",
            )

        # return Report(<literals>, True, ...): a success built from constants
        report = _constant_success_report(ret_val, node, content)
        if report is not None:
            return self.create_issue_from_node(
                node,
                file,
                message=(
                    f"Function '{node.name}'{note} returns a constant success report "
                    f"{report} - nothing is checked or done"
                ),
                suggestion="Report the outcome of real work, or a failure the caller can see",
            )

        return None


class ReturnInputStubPattern(_IntentAwarePattern):
    """Detect functions that only log and then return one of their arguments unchanged.

    `logger.info("normalizing"); return records` performs none of the work its
    name and docstring promise. A bare `return value` (an identity function or
    a default hook) is not reported: the log line is what makes the body look
    like an implementation. Declared intent (contracts, overrides, accessors)
    is honoured as for return_constant_stub.
    """

    id = "return_input_stub"
    severity = Severity.MEDIUM
    axis = Axis.QUALITY
    message = "Function only logs and returns an argument unchanged - likely stub"

    def check_node(self, node: ast.AST, file, content) -> Optional[Issue]:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return None
        if node.name.startswith("__") or _has_abstractmethod(node):
            return None
        body = _strip_docstring(node.body)
        final = _final_return(body, self._shadowed())
        if final is None or not isinstance(final.value, ast.Name):
            return None
        note = _cosmetic_note(body)
        if not note or self._declared(node, final) or self._registered(node):
            return None
        if _logging_job(node.name):
            return None
        arguments = node.args.posonlyargs + node.args.args + node.args.kwonlyargs
        names = {a.arg for a in arguments} - {"self", "cls"}
        if final.value.id not in names:
            return None
        return self.create_issue_from_node(
            node,
            file,
            message=(
                f"Function '{node.name}'{note} returns its argument "
                f"'{final.value.id}' unchanged - likely stub"
            ),
            suggestion="Implement the transformation the function promises, or remove it",
        )


class InterfaceOnlyClassPattern(_IntentAwarePattern):
    """Detect classes with only abstract methods or pass."""

    id = "interface_only_class"
    severity = Severity.HIGH
    axis = Axis.QUALITY
    message = "Class contains only abstract methods or placeholders"

    def _count_placeholder_methods(
        self, methods: List[Union[ast.FunctionDef, ast.AsyncFunctionDef]]
    ) -> int:
        """Count non-dunder, non-abstract methods whose body is a single placeholder statement."""
        count = 0
        for method in methods:
            if method.name.startswith("__") and method.name.endswith("__"):
                continue
            if _has_abstractmethod(method):
                continue
            body = _strip_docstring(method.body)
            if (
                len(body) == 1
                and _is_placeholder_stmt(body[0])
                and not self._declared(method, body[0])
            ):
                count += 1
        return count

    def check_node(self, node: ast.AST, file, content) -> Optional[Issue]:
        if not isinstance(node, ast.ClassDef):
            return None
        # A declared interface (ABC / Protocol) or a class its module
        # subclasses is meant to hold contracts.
        if self._intent is not None and self._intent.is_interface_class(node):
            return None
        # An @overload line is a signature of the method below it, not a method of its own.
        methods = [m for m in methods_of(node) if not self._overload(m)]
        if not methods:
            return None
        placeholder_count = self._count_placeholder_methods(methods)
        if placeholder_count >= len(methods) * 0.50 and placeholder_count > 0:
            return self.create_issue_from_node(
                node,
                file,
                message=f"Class has {placeholder_count}/{len(methods)} placeholder methods",
                suggestion="Implement the methods, or mark them @abstractmethod if this is an interface",
            )
        return None
