#!/usr/bin/env python3
"""grimp_census.py <pkg> [src_root]: cycle cut-edges per package, _private module reach, IO-in-core heuristic.

census.py adapter_grimp runs it under uvx --with grimp.
"""

import json
import re
import sys

import grimp  # pyright: ignore[reportMissingImports]  # uvx --with grimp

pkg = sys.argv[1]
sys.path.insert(0, sys.argv[2] if len(sys.argv) > 2 else ".")  # source root
g = grimp.build_graph(pkg, include_external_packages=True, cache_dir=None)
internal = {m for m in g.modules if m == pkg or m.startswith(pkg + ".")}
packages = sorted(m for m in internal if g.find_children(m))
out = []
for p in packages:  # nominate_cycle_breakers only sees cycles among p's direct children
    for importer, imported in sorted(g.nominate_cycle_breakers(p)):
        d = g.get_import_details(importer=importer, imported=imported)
        out.append(
            {
                "id": "import-cycle",
                "package": p,
                "cut": [importer, imported],
                "line": d[0]["line_number"] if d else None,
            }
        )
for m in sorted(internal):
    for imp in sorted(g.find_modules_directly_imported_by(m)):
        parts = imp.split(".")
        priv = [
            i
            for i, s in enumerate(parts)
            if s.startswith("_") and not s.startswith("__")
        ]
        if priv and imp in internal:
            owner = ".".join(parts[: priv[0]])
            if not (m == owner or m.startswith(owner + ".")):
                out.append(
                    {
                        "id": "protected-member-access",
                        "kind": "private-module-reach",
                        "importer": m,
                        "imported": imp,
                    }
                )
        if re.search(r"(^|\.)(core|domain|model|logic)(\.|$)", m) and (
            re.search(r"(^|\.)(io|infra|adapters?|db|http|clients?)(\.|$)", imp)
            and imp in internal
            or imp.split(".")[0]
            in {
                "requests",
                "httpx",
                "psycopg",
                "psycopg2",
                "sqlalchemy",
                "boto3",
                "redis",
                "aiohttp",
                "subprocess",
                "socket",
            }
        ):
            out.append(
                {
                    "id": "layering-violation",
                    "kind": "io-in-core-heuristic",
                    "importer": m,
                    "imported": imp,
                }
            )
print(json.dumps(out, indent=1))
