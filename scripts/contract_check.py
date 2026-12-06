"""List the API routes the web app calls and compare them with the FastAPI routes (read-only helper).

Usage: python scripts/contract_check.py
Method is read from a nearby `method: 'POST'`; absent means GET. Path parameters `${...}` match `{...}`.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

CALL = re.compile(r"""[`'"](/api/[A-Za-z0-9_\-/${}.:?=&]*)[`'"](?=((?:(?!/api/)[^;]){0,240}))""", re.S)


def frontend_calls() -> dict[tuple[str, str], list[str]]:
    calls: dict[tuple[str, str], list[str]] = {}
    for path in sorted((ROOT / "web" / "src").rglob("*.ts*")):
        if ".test." in path.name or "/test/" in path.as_posix():
            continue
        text = path.read_text(encoding="utf-8")
        for match in CALL.finditer(text):
            url = re.sub(r"\$\{[^}]*\}", "{}", match.group(1)).split("?")[0].rstrip("/")
            method_match = re.search(r"method:\s*['\"](\w+)['\"]", match.group(2))
            method = method_match.group(1).upper() if method_match else "GET"
            if not method_match and re.search(r"\bact\(\s*$", text[max(0, match.start() - 16):match.start()]):
                method = "POST"                        # FactsTab's `act('/api/...', body)` helper always POSTs
            if not method_match and re.match(r"\s*:\s*[`'\"]/api/", text[match.end():match.end() + 16]):
                continue                               # first branch of `cond ? '/a' : '/b'`: the options after it belong to both
            calls.setdefault((method, url), []).append(path.relative_to(ROOT).as_posix())
    return calls


def backend_routes() -> set[tuple[str, str]]:
    """Walk the router modules directly (`app.openapi()` is not used: it fails on unresolved annotations)."""
    import importlib
    import pkgutil

    import jobhunt.api as api_package

    routes: set[tuple[str, str]] = set()
    for module_info in pkgutil.iter_modules(api_package.__path__):
        if not module_info.name.startswith("routes_"):
            continue
        router = getattr(importlib.import_module(f"jobhunt.api.{module_info.name}"), "router", None)
        for route in getattr(router, "routes", []):
            for method in getattr(route, "methods", None) or ():
                routes.add((method, re.sub(r"\{[^}]*\}", "{}", route.path).rstrip("/")))
    return routes


def main() -> int:
    calls = frontend_calls()
    routes = backend_routes()
    missing = [(k, v) for k, v in sorted(calls.items()) if k not in routes]
    called = {k for k in calls}
    unused = sorted(r for r in routes if r not in called and r[1].startswith("/api"))
    print(f"frontend calls: {len(calls)}  backend routes: {len(routes)}")
    print("\nFRONTEND CALLS WITH NO MATCHING BACKEND ROUTE:")
    for (method, url), files in missing:
        print(f"  {method:6} {url}   <- {', '.join(sorted(set(files)))}")
    print("\nBACKEND ROUTES THE FRONTEND NEVER CALLS:")
    for method, url in unused:
        print(f"  {method:6} {url}")
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
