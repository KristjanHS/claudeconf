#!/usr/bin/env python3
"""py_abstraction_probe — B4b needless-abstraction census probe (stdlib ast only, py>=3.10).

usage: python3 -I py_abstraction_probe.py <repoRoot> [--public pkg/__init__.py,...]
emits JSONL {id, kind, file, line, name, evidence, exempt}
Reference resolution is name-based (over-counts fan-in on purpose: a false extra
reference suppresses a finding, it never creates one).
"""

from __future__ import annotations

import ast
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

SKIP_DIRS = {
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".git",
    "build",
    "dist",
    ".tox",
    ".mypy_cache",
}
TEST_RE = re.compile(
    r"(^|/)(tests?|testing|fixtures?|conftest\.py$)|(^|/)test_[^/]*\.py$|_test\.py$"
)
FAKE_RE = re.compile(r"^(Fake|Mock|Stub|Dummy|InMemory|Noop|Test)[A-Z_]")
FACTORY_RE = re.compile(r"^(make|create|build|new|get)_\w+$|^(make|create|build)$")
# decorators that register a function with a framework / make it an entry point or contract
HOOK_DECOS = re.compile(
    r"(route|get|post|put|patch|delete|websocket|command|group|fixture|task|receiver|hookimpl|register|on_event|middleware|exception_handler|callback|validator|field_validator|model_validator|property|setter|cached_property|override|abstractmethod|singledispatch)"
)


def rel(root: Path, p: Path) -> str:
    return str(p.relative_to(root))


def files(root: Path):
    for p in root.rglob("*.py"):
        if not SKIP_DIRS.intersection(p.parts):
            yield p


def deco_names(fn) -> list[str]:
    out = []
    for d in fn.decorator_list:
        d = d.func if isinstance(d, ast.Call) else d
        out.append(ast.unparse(d))
    return out


def body_no_doc(fn):
    b = fn.body
    if (
        b
        and isinstance(b[0], ast.Expr)
        and isinstance(b[0].value, ast.Constant)
        and isinstance(b[0].value.value, str)
    ):
        b = b[1:]
    return b


def params_of(fn) -> list[ast.arg]:
    a = fn.args
    return a.posonlyargs + a.args + a.kwonlyargs


def defaults_of(fn) -> dict[str, ast.expr]:
    a = fn.args
    pos = a.posonlyargs + a.args
    out = {p.arg: d for p, d in zip(pos[len(pos) - len(a.defaults) :], a.defaults)}
    out.update({p.arg: d for p, d in zip(a.kwonlyargs, a.kw_defaults) if d is not None})
    return out


def forward_kind(fn, is_method: bool):
    body = body_no_doc(fn)
    if (
        len(body) != 1
        or not isinstance(body[0], (ast.Return, ast.Expr))
        or body[0].value is None
    ):
        return None
    call = body[0].value
    if isinstance(call, ast.Await):
        call = call.value
    if not isinstance(call, ast.Call):
        return None
    params = [p.arg for p in params_of(fn)]
    if is_method and params and params[0] in ("self", "cls"):
        params = params[1:]
    if not params:
        return None  # zero-arg wrappers are seams (clock/env), not forwarding
    args = [ast.unparse(a) for a in call.args] + [
        f"{k.arg}={ast.unparse(k.value)}" if k.arg else f"**{ast.unparse(k.value)}"
        for k in call.keywords
    ]
    norm = [
        a.split("=", 1)[1]
        if "=" in a
        and not a.startswith("**")
        and a.split("=", 1)[0] == a.split("=", 1)[1]
        else a
        for a in args
    ]
    norm = [a.lstrip("*") for a in norm]
    callee = ast.unparse(call.func)
    if sorted(norm) == sorted(params) and len(norm) == len(params):
        if is_method and re.match(r"^self\.\w+\.\w+$", callee):
            return {
                "forward": "field-forward",
                "callee": callee,
                "field": callee.split(".")[1],
            }
        return {"forward": "same-args", "callee": callee}
    return None


def main() -> int:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    public_files = []
    if "--public" in sys.argv:
        public_files = [
            root / p for p in sys.argv[sys.argv.index("--public") + 1].split(",")
        ]
    trees: dict[Path, ast.Module] = {}
    for p in files(root):
        try:
            trees[p] = ast.parse(
                p.read_text(encoding="utf-8", errors="replace"), filename=str(p)
            )
        except SyntaxError:
            continue
    is_test = {p: bool(TEST_RE.search(rel(root, p))) for p in trees}

    # ---- indices --------------------------------------------------------
    public: set[str] = set()
    for pf in public_files + [p for p in trees if p.name == "__init__.py"]:
        t = trees.get(pf)
        if not t:
            continue
        for n in ast.walk(t):
            if (
                isinstance(n, ast.Assign)
                and any(
                    isinstance(x, ast.Name) and x.id == "__all__" for x in n.targets
                )
                and isinstance(n.value, (ast.List, ast.Tuple))
            ):
                public.update(
                    e.value for e in n.value.elts if isinstance(e, ast.Constant)
                )
            if pf in public_files and isinstance(n, ast.ImportFrom):
                public.update(a.asname or a.name for a in n.names)
    name_uses: dict[str, list[tuple[Path, ast.AST]]] = defaultdict(
        list
    )  # bare Name loads + attribute names
    call_sites: dict[str, list[tuple[Path, ast.Call]]] = defaultdict(list)
    escapes: dict[str, int] = defaultdict(int)  # name used as a value (not called)
    classes: dict[str, list[tuple[Path, ast.ClassDef]]] = defaultdict(list)
    for p, t in trees.items():
        called = set()
        for n in ast.walk(t):
            if isinstance(n, ast.Call):
                f = n.func
                nm = (
                    f.id
                    if isinstance(f, ast.Name)
                    else f.attr
                    if isinstance(f, ast.Attribute)
                    else None
                )
                if nm:
                    call_sites[nm].append((p, n))
                    called.add(id(f))
            if isinstance(n, ast.ClassDef):
                classes[n.name].append((p, n))
        for n in ast.walk(t):
            nm = (
                n.id
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
                else n.attr
                if isinstance(n, ast.Attribute)
                else None
            )
            if nm:
                name_uses[nm].append((p, n))
                if id(n) not in called:
                    escapes[nm] += 1

    def emit(**o):
        print(json.dumps(o))

    def base_names(c: ast.ClassDef) -> list[str]:
        return [ast.unparse(b).split(".")[-1].split("[")[0] for b in c.bases]

    def overrides(cls: ast.ClassDef, meth: str) -> bool:
        for b in base_names(cls):
            if b in ("object",):
                continue
            if b not in classes:
                return True  # external base: assume contract
            for _, bc in classes[b]:
                if any(
                    isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and m.name == meth
                    for m in bc.body
                ) or overrides(bc, meth):
                    return True
        return False

    def exempt(p: Path, node, name: str) -> list[str]:
        r = []
        if name in public:
            r.append("public-api")
        if is_test[p]:
            r.append("test-code")
        decos = deco_names(node) if hasattr(node, "decorator_list") else []
        if any(HOOK_DECOS.search(d) for d in decos):
            r.append("framework-hook:" + ",".join(decos))
        if name.startswith("__") and name.endswith("__"):
            r.append("dunder")
        return r

    for p, t in trees.items():
        f = rel(root, p)
        mod_fns = [
            n for n in t.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        ]
        for fn in mod_fns:
            ex = exempt(p, fn, fn.name)
            refs = [u for u in name_uses[fn.name] if u[1] is not fn]
            fk = forward_kind(fn, False)
            if fk:
                origin = (
                    "local"
                    if fk["callee"].split(".")[-1]
                    in {
                        d.name
                        for tt in trees.values()
                        for d in ast.walk(tt)
                        if isinstance(
                            d, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                        )
                    }
                    else "external"
                )
                emit(
                    id="needless-indirection",
                    kind="pass-through",
                    file=f,
                    line=fn.lineno,
                    name=fn.name,
                    evidence={**fk, "calleeOrigin": origin, "fanIn": len(refs)},
                    exempt=ex + (["dispatch-entry"] if escapes.get(fn.name) else []),
                    tier="strong"
                    if origin == "local" and "." not in fk["callee"]
                    else "weak",
                )
            elif (
                "--weak" in sys.argv
                and len(refs) == 1
                and not isinstance(
                    body_no_doc(fn)[0],
                    (ast.For, ast.While, ast.If, ast.With, ast.Try, ast.Match),
                )
                and len(body_no_doc(fn)) <= 1
                and fn.name.startswith("_")
                and not fn.decorator_list
            ):
                emit(
                    id="needless-indirection",
                    kind="single-caller-trivial",
                    file=f,
                    line=fn.lineno,
                    name=fn.name,
                    evidence={
                        "fanIn": 1,
                        "caller": f"{rel(root, refs[0][0])}:{refs[0][1].lineno}",
                    },
                    exempt=ex,
                )
            knobs(fn, fn.name, f, ex, call_sites, escapes, emit, is_test, method=False)
            # one-product factory
            if FACTORY_RE.match(fn.name):
                prods = {
                    ast.unparse(c.func)
                    for c in ast.walk(fn)
                    if isinstance(c, ast.Call)
                    and ast.unparse(c.func).split(".")[-1] in classes
                }
                branches = any(
                    isinstance(c, (ast.If, ast.Match, ast.IfExp)) for c in ast.walk(fn)
                )
                if len(prods) == 1 and not branches:
                    emit(
                        id="speculative-generality",
                        kind="one-product-factory",
                        file=f,
                        line=fn.lineno,
                        name=fn.name,
                        evidence={"product": prods.pop()},
                        exempt=ex,
                    )
        # one-entry registry: module-level dict literal with one entry whose value is a repo class/function
        for n in t.body:
            tgt, val = (
                (n.targets[0], n.value)
                if isinstance(n, ast.Assign)
                else (n.target, n.value)
                if isinstance(n, ast.AnnAssign)
                else (None, None)
            )
            if (
                isinstance(tgt, ast.Name)
                and isinstance(val, ast.Dict)
                and len(val.keys) == 1
            ):
                v = ast.unparse(val.values[0]).split(".")[-1]
                if v in classes or any(
                    isinstance(d, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and d.name == v
                    for tt in trees.values()
                    for d in tt.body
                ):
                    emit(
                        id="speculative-generality",
                        kind="one-entry-registry",
                        file=f,
                        line=n.lineno,
                        name=tgt.id,
                        evidence={"keys": [ast.unparse(k) for k in val.keys]},
                        exempt=exempt(p, n, tgt.id),
                    )
        for c in [n for n in ast.walk(t) if isinstance(n, ast.ClassDef)]:
            methods = [
                m
                for m in c.body
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            bases = base_names(c)
            cex = exempt(p, c, c.name)
            # class-as-namespace: only static/class methods, no __init__, no bases, >=1 method
            if (
                methods
                and not bases
                and all(
                    {"staticmethod", "classmethod"} & set(deco_names(m))
                    for m in methods
                )
            ):
                emit(
                    id="class-as-namespace",
                    kind="static-only-class",
                    file=f,
                    line=c.lineno,
                    name=c.name,
                    evidence={"methods": [m.name for m in methods]},
                    exempt=cex,
                )
            public_m = [m for m in methods if not m.name.startswith("_")]
            init = next((m for m in methods if m.name == "__init__"), None)
            if (
                init
                and len(public_m) == 1
                and len(methods) == 2
                and not bases
                and not c.decorator_list
            ):
                mutates = any(
                    isinstance(a, (ast.Assign, ast.AugAssign))
                    and any(
                        isinstance(x, ast.Attribute)
                        and ast.unparse(x).startswith("self.")
                        for x in (
                            a.targets if isinstance(a, ast.Assign) else [a.target]
                        )
                    )
                    for a in ast.walk(public_m[0])
                )
                chained = [
                    cs
                    for q, cs in call_sites[public_m[0].name]
                    if isinstance(cs.func, ast.Attribute)
                    and isinstance(cs.func.value, ast.Call)
                    and ast.unparse(cs.func.value.func).split(".")[-1] == c.name
                ]
                if (
                    not mutates
                    and call_sites[c.name]
                    and len(chained) == len(call_sites[c.name])
                ):
                    emit(
                        id="class-as-namespace",
                        kind="function-shaped-class",
                        file=f,
                        line=c.lineno,
                        name=c.name,
                        evidence={
                            "method": public_m[0].name,
                            "instantiations": len(call_sites[c.name]),
                        },
                        exempt=cex,
                    )
            # middle man: every public method forwards to the same __init__-injected field
            fwds = [forward_kind(m, True) for m in public_m if not overrides(c, m.name)]
            if (
                init
                and len(fwds) >= 2
                and all(x and x["forward"] == "field-forward" for x in fwds)
                and len({x["field"] for x in fwds}) == 1
            ):
                fld = fwds[0]["field"]
                injected = any(
                    isinstance(a, ast.Assign)
                    and ast.unparse(a.targets[0]) == f"self.{fld}"
                    and isinstance(a.value, ast.Name)
                    and a.value.id in [q.arg for q in params_of(init)]
                    for a in ast.walk(init)
                )
                if injected:
                    emit(
                        id="needless-indirection",
                        kind="middle-man-class",
                        file=f,
                        line=c.lineno,
                        name=c.name,
                        evidence={"methods": len(fwds), "delegate": fld},
                        exempt=cex,
                    )
            for m in methods:
                if (
                    m.name != "__init__"
                    and not overrides(c, m.name)
                    and not m.name.startswith("__")
                ):
                    knobs(
                        m,
                        m.name,
                        f,
                        exempt(p, m, m.name) + cex,
                        call_sites,
                        escapes,
                        emit,
                        is_test,
                        method=True,
                    )
            # single-implementation ABC / Protocol
            is_proto = "Protocol" in bases
            is_abc = "ABC" in bases or any(
                "abstractmethod" in deco_names(m) for m in methods
            )
            if not (is_proto or is_abc) or is_test[p]:
                continue
            req = {m.name for m in methods if not m.name.startswith("_")}
            prod, fakes = [], []
            for nm, defs in classes.items():
                for q, k in defs:
                    if k is c:
                        continue
                    nominal = c.name in base_names(k)
                    structural = (
                        is_proto
                        and req
                        and req
                        <= {
                            m.name
                            for m in k.body
                            if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
                        }
                    )
                    if nominal or structural:
                        (fakes if is_test[q] or FAKE_RE.match(nm) else prod).append(nm)
            test_refs = sum(1 for q, _ in name_uses[c.name] if is_test[q])
            if len(prod) <= 1:
                if fakes or test_refs:
                    cex = cex + ["port-with-test-fake"]
                emit(
                    id="speculative-generality",
                    kind="single-impl" if prod else "zero-impl",
                    file=f,
                    line=c.lineno,
                    name=c.name,
                    evidence={
                        "kind": "Protocol" if is_proto else "ABC",
                        "prodImpl": prod,
                        "testImpl": fakes,
                        "testRefs": test_refs,
                    },
                    exempt=cex,
                )
    return 0


def knobs(fn, name, f, ex, call_sites, escapes, emit, is_test, method):
    if escapes.get(name, 0) and not method:
        return  # referenced as a value (callback / registry / getattr) -> call sites incomplete
    calls = [c for q, c in call_sites.get(name, []) if not is_test[q]]
    test_calls = [c for q, c in call_sites.get(name, []) if is_test[q]]
    if not calls or any(
        any(k.arg is None for k in c.keywords)
        or any(isinstance(a, ast.Starred) for a in c.args)
        for c in calls
    ):
        return  # no prod caller, or **kw / *args spread -> unknowable
    pos = [p.arg for p in fn.args.posonlyargs + fn.args.args]
    if method and pos and pos[0] in ("self", "cls"):
        pos = pos[1:]
    for pname, default in defaults_of(fn).items():
        idx = pos.index(pname) if pname in pos else None
        passed = [
            c
            for c in calls
            if (idx is not None and len(c.args) > idx)
            or any(k.arg == pname for k in c.keywords)
        ]
        if not passed:
            seam = [
                c
                for c in test_calls
                if (idx is not None and len(c.args) > idx)
                or any(k.arg == pname for k in c.keywords)
            ]
            emit(
                id="unused-knobs",
                kind="param-never-passed",
                file=f,
                line=fn.lineno,
                name=f"{name}({pname})",
                evidence={
                    "callSites": len(calls),
                    "default": ast.unparse(default),
                    "testPassed": len(seam),
                },
                exempt=ex + (["test-seam"] if seam else []),
            )
    for i, pname in enumerate(pos):
        vals = []
        for c in calls:
            a = (
                c.args[i]
                if len(c.args) > i
                else next((k.value for k in c.keywords if k.arg == pname), None)
            )
            vals.append(ast.unparse(a) if isinstance(a, ast.Constant) else None)
        if len(calls) >= 2 and all(v is not None and v == vals[0] for v in vals):
            emit(
                id="unused-knobs",
                kind="always-same-literal",
                file=f,
                line=fn.lineno,
                name=f"{name}({pname})",
                evidence={"callSites": len(calls), "literal": vals[0]},
                exempt=ex,
            )


if __name__ == "__main__":
    sys.exit(main())
