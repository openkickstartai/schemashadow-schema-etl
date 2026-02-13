#!/usr/bin/env python3
"""SchemaShadow - Extract implicit schema contracts from Python ETL code."""
import ast, json, sys, argparse
from dataclasses import dataclass, asdict


@dataclass
class Assumption:
    column: str; line: int; kind: str; detail: str = ""


class Extractor(ast.NodeVisitor):
    def __init__(self):
        self.items = []

    def _add(self, c, ln, k, d=""):
        self.items.append(Assumption(c, ln, k, d))

    def _str(self, n):
        return n.value if isinstance(n, ast.Constant) and isinstance(n.value, str) else None

    def _strs(self, n):
        if isinstance(n, ast.List):
            return [s for e in n.elts if (s := self._str(e))]
        s = self._str(n)
        return [s] if s else []

    def visit_Subscript(self, node):
        c = self._str(node.slice) if not isinstance(node.slice, ast.Tuple) else None
        if c:
            self._add(c, node.lineno, "exists")
        self.generic_visit(node)

    def visit_Call(self, node):
        if isinstance(node.func, ast.Attribute):
            m = node.func.attr
            kws = {k.arg: k.value for k in node.keywords}
            if m in ("groupby", "sort_values", "drop_duplicates") and node.args:
                for c in self._strs(node.args[0]):
                    self._add(c, node.lineno, "exists", m)
            elif m == "merge" and "on" in kws:
                for c in self._strs(kws["on"]):
                    self._add(c, node.lineno, "exists", "merge key")
            elif m == "dropna" and "subset" in kws:
                for c in self._strs(kws["subset"]):
                    self._add(c, node.lineno, "nullable", "dropna")
            elif m == "fillna" and isinstance(node.func.value, ast.Subscript):
                c = self._str(node.func.value.slice)
                if c:
                    self._add(c, node.lineno, "nullable", "fillna")
            elif m == "astype" and isinstance(node.func.value, ast.Subscript):
                c = self._str(node.func.value.slice)
                if c and node.args:
                    a = node.args[0]
                    t = a.id if isinstance(a, ast.Name) else str(a.value) if isinstance(a, ast.Constant) else ""
                    if t:
                        self._add(c, node.lineno, "type", t)
            elif m == "rename" and "columns" in kws and isinstance(kws["columns"], ast.Dict):
                for key in kws["columns"].keys:
                    c = self._str(key)
                    if c:
                        self._add(c, node.lineno, "exists", "rename")
        self.generic_visit(node)

    def visit_Compare(self, node):
        if isinstance(node.left, ast.Subscript):
            c = self._str(node.left.slice)
            if c and node.comparators and isinstance(node.comparators[0], ast.Constant):
                v = node.comparators[0].value
                if isinstance(v, (int, float)):
                    ops = {ast.Gt: ">", ast.Lt: "<", ast.GtE: ">=", ast.LtE: "<=",
                           ast.Eq: "==", ast.NotEq: "!="}
                    self._add(c, node.lineno, "type", "numeric")
                    self._add(c, node.lineno, "constraint", f"{ops.get(type(node.ops[0]), '?')} {v}")
        self.generic_visit(node)


def extract(source):
    ext = Extractor()
    ext.visit(ast.parse(source))
    return [asdict(a) for a in ext.items]


def build_schema(assumptions):
    schema = {}
    for a in assumptions:
        c = a["column"]
        if c not in schema:
            schema[c] = {"types": [], "constraints": [], "nullable": None}
        if a["kind"] == "type" and a["detail"] not in schema[c]["types"]:
            schema[c]["types"].append(a["detail"])
        if a["kind"] == "constraint":
            schema[c]["constraints"].append(a["detail"])
        if a["kind"] == "nullable":
            schema[c]["nullable"] = True
    return schema


def diff_schema(shadow, actual):
    drifts = []
    for col, spec in shadow.items():
        if col not in actual:
            drifts.append({"column": col, "issue": "missing in actual schema"})
            continue
        at = actual[col].get("type", "")
        for et in spec["types"]:
            if et in ("int", "int64", "numeric") and at in ("string", "text", "varchar"):
                drifts.append({"column": col, "issue": f"expected {et}, got {at}"})
    return drifts


def to_sarif(assumptions, drifts, fpath):
    results = []
    seen = set()
    for d in drifts:
        for a in assumptions:
            if a["column"] == d["column"] and a["column"] not in seen:
                seen.add(a["column"])
                results.append({"ruleId": "schema-drift", "level": "error",
                    "message": {"text": f"{d['column']}: {d['issue']}"},
                    "locations": [{"physicalLocation": {"artifactLocation": {"uri": fpath},
                        "region": {"startLine": a["line"]}}}]})
    return {"version": "2.1.0", "runs": [{"tool": {"driver": {
        "name": "SchemaShadow", "version": "0.1.0"}}, "results": results}]}


def main():
    p = argparse.ArgumentParser(prog="schemashadow")
    p.add_argument("file", help="Python file to analyze")
    p.add_argument("--actual-schema", help="Actual schema JSON for drift check")
    p.add_argument("--format", choices=["json", "sarif", "summary"], default="summary")
    args = p.parse_args()
    with open(args.file) as f:
        assumptions = extract(f.read())
    shadow = build_schema(assumptions)
    drifts = []
    if args.actual_schema:
        with open(args.actual_schema) as f:
            drifts = diff_schema(shadow, json.load(f))
    if args.format == "sarif":
        print(json.dumps(to_sarif(assumptions, drifts, args.file), indent=2))
    elif args.format == "json":
        print(json.dumps({"shadow_schema": shadow, "assumptions": assumptions, "drifts": drifts}, indent=2))
    else:
        print(f"SchemaShadow: {args.file}")
        print(f"{len(assumptions)} assumptions across {len(shadow)} columns\n")
        for c, s in shadow.items():
            print(f"  {c}: types={s['types']} constraints={s['constraints']} nullable={s['nullable']}")
        if drifts:
            print("\n\u26a0 DRIFT DETECTED:")
            for d in drifts:
                print(f"  {d['column']}: {d['issue']}")
    sys.exit(1 if drifts else 0)


if __name__ == "__main__":
    main()
