"""Imports of app/ form no cycle, neither between files nor between folders (deferred imports included)."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _graph() -> dict[str, set[str]]:
    """Module -> modules of app it imports (anywhere in the file, `from app import x` resolved to app.x)."""
    files = {}
    for f in (ROOT / "app").rglob("*.py"):
        name = ".".join(f.relative_to(ROOT).with_suffix("").parts)
        files[name.removesuffix(".__init__")] = f

    def resolve(name: str) -> str | None:
        while name and name not in files:
            name = name.rpartition(".")[0]
        return name or None

    graph = {}
    for mod, f in files.items():
        deps = set()
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [f"{node.module}.{a.name}" for a in node.names]
            else:
                continue
            deps |= {r for n in names if n.startswith("app") and (r := resolve(n)) and r != mod}
        graph[mod] = deps
    return graph


def _cycles(graph: dict[str, set[str]]) -> list[list[str]]:
    """Strongly connected components of more than one node (Tarjan, iterative)."""
    index, low, on, stack, out = {}, {}, set(), [], []

    def visit(node: str) -> None:
        index[node] = low[node] = len(index)
        stack.append(node)
        on.add(node)

    for start in graph:
        if start in index:
            continue
        work = [(start, iter(sorted(graph.get(start, ()))))]
        visit(start)
        while work:
            node, it = work[-1]
            nxt = next(it, None)
            if nxt is not None:
                if nxt not in index:
                    visit(nxt)
                    work.append((nxt, iter(sorted(graph.get(nxt, ())))))
                elif nxt in on:
                    low[node] = min(low[node], index[nxt])
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[node])
            if low[node] == index[node]:
                comp = []
                while True:
                    w = stack.pop()
                    on.discard(w)
                    comp.append(w)
                    if w == node:
                        break
                if len(comp) > 1:
                    out.append(sorted(comp))
    return out


def test_no_import_cycle_between_files():
    """No module of app/ imports, directly or through others, a module that imports it back."""
    assert _cycles(_graph()) == []


def test_no_import_cycle_between_folders():
    """Folders of app/ (api, fitness, plan...) depend on each other in one direction only; the root
    package (main.py) counts as one folder."""
    folders: dict[str, set[str]] = {}
    for mod, deps in _graph().items():
        parts = mod.split(".")
        folder = parts[1] if len(parts) > 2 or (ROOT / "app" / parts[-1]).is_dir() else "app"
        for dep in deps:
            dp = dep.split(".")
            dep_folder = dp[1] if len(dp) > 2 or (ROOT / "app" / dp[-1]).is_dir() else "app"
            if dep_folder != folder:
                folders.setdefault(folder, set()).add(dep_folder)
    assert _cycles(folders) == []


def test_season_layer_reads_only_goal_profiles_from_plan():
    """app.season sits above fitness / goals and below the plan: of app.plan it imports only the goal profiles
    (the plan reads seasons, not the reverse)."""
    graph = _graph()
    wrong = {mod: sorted(d for d in deps if d.startswith("app.plan") and d != "app.plan.goal_profile")
             for mod, deps in graph.items() if mod.startswith("app.season")}
    assert not any(wrong.values()), wrong
