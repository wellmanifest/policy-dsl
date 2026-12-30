"""Compare the Policy DSL reference engines with GoRules ZEN and OPA on the same cases.

Usage: python policy_engine_comparison.py --opa OPA_BINARY --result FILE   (needs `zen-engine`)

The conditions and actions of both engines are generated from the Policy IR, so no rule is
copied by hand. Each engine returns the whole decision itself. `plain` runs the rules only.
`guarded` also lets the engine check its input with the same JSON Schema; a refused input
is UNKNOWN. Nothing is executed or granted.
"""
import argparse
import importlib.metadata
import importlib.util
import itertools
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import zen

EFFECTS = ("BLE_CONNECT", "BLE_PAIR", "BLE_SCAN", "DEVICE_CONFIG", "FIRMWARE_UPDATE")
FILES = {"device": "device.policy", "sales": "subactor-sales.policy"}
MISSING = object()
REFUSED = {"verdict": "UNKNOWN_INPUT"}


def reference(root, name):
    path = root / "profiles" / name / "reference_engine.py"
    spec = importlib.util.spec_from_file_location(name + "_engine", path)
    engine = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = engine
    spec.loader.exec_module(engine)
    return engine, engine.CHECK.parse((path.parent / FILES[name]).read_text(encoding="utf-8"))


class Rego:
    """One named rule for each logical node. A missing fact makes a comparison undefined."""

    def __init__(self, constants):
        self.constants, self.lines, self.count = constants, [], 0

    def value(self, node):
        if node["node"] == "literal":
            return json.dumps(node["value"])
        if node["name"] in self.constants:
            return json.dumps(self.constants[node["name"]])
        return "input." + node["name"]

    def test(self, node):
        if node["node"] == "symbol":
            return self.value(node) + " == true"
        operator = node["operator"]
        if operator in ("AND", "OR", "NOT"):
            self.count += 1
            name = f"e{self.count}"
            parts = [self.test(node[k]) for k in (("operand",) if operator == "NOT" else ("left", "right"))]
            bodies = [f"not {parts[0]}"] if operator == "NOT" else ["; ".join(parts)] if operator == "AND" else parts
            self.lines += [f"{name} if {{ {body} }}" for body in bodies]
            return name
        return f"{self.value(node['left'])} {({'=': '==', 'IN': 'in'}).get(operator, operator)} {self.value(node['right'])}"


class Zen:
    def __init__(self, constants):
        self.constants = constants

    def value(self, node):
        if node["node"] == "literal":
            return json.dumps(node["value"])
        return json.dumps(self.constants[node["name"]]) if node["name"] in self.constants else node["name"]

    def test(self, node):
        if node["node"] == "symbol":
            return node["name"] + " == true"
        operator = node["operator"]
        if operator == "NOT":
            return f"not ({self.test(node['operand'])})"
        if operator in ("AND", "OR"):
            return f"({self.test(node['left'])}) {operator.lower()} ({self.test(node['right'])})"
        return f"{self.value(node['left'])} {({'=': '==', 'IN': 'in'}).get(operator, operator)} {self.value(node['right'])}"


def constants(ir):
    found = {}
    for binding in ir["bindings"]:
        node = binding["value"]
        found[binding["name"]] = [found[i["name"]] for i in node["items"]] if node["node"] == "list" else node["value"]
    return found


def effects(rule, render, known):
    """Source text of the actions of one rule, in the language of `render`."""
    def text(node):
        if node["node"] == "symbol" and node["name"] not in known:
            return json.dumps(node["name"])
        return render.value(node)

    records, lists = [], {"ALLOW": [], "REQUIRE": []}
    for action in rule["actions"]:
        assert action["guard"] is None
        if action["opcode"] == "RECORD":
            key, value = action["payload"]["items"]
            records.append(f"{json.dumps(key['name'])}: {text(value)}")
        else:
            lists[action["opcode"]].append(text(action["payload"]))
    denied = [f"[{json.dumps(a['opcode'])}, {text(a['payload']) if a['payload'] else 'null'}]" for a in rule["forbidden"]]
    return {"records": "{" + ", ".join(records) + "}", "allow": "[" + ", ".join(lists["ALLOW"]) + "]",
            "require": "[" + ", ".join(lists["REQUIRE"]) + "]", "forbid": "[" + ", ".join(denied) + "]"}


def rego_policy(ir, known, name, schema):
    render = Rego(constants(ir))
    rows = []
    for number, rule in enumerate(ir["rules"]):
        test = render.test(rule["condition"])
        fields = ", ".join(f'"{k}": {v}' for k, v in effects(rule, render, known).items())
        rows.append(f'hits[{number}] := {{"rule": "{rule["id"]}", {fields}}} if {{ {test} }}')
    lines = ["package comparison", *render.lines, *rows, "order := sort(object.keys(hits))",
             "matched := [hits[n].rule | some n in order]",
             "allowed := {x | some h in hits; some x in h.allow}", "denied := {x | some h in hits; some x in h.forbid}",
             "required := {x | some h in hits; some x in h.require}",
             "records := object.union_n([hits[n].records | some n in order])"]
    if name == "device":
        lines += ["closed if records.ADOPTION_STATUS == \"FAIL_CLOSED\"",
                  "menu := set() if closed else := {x | some x in allowed; not [x, null] in denied}",
                  "default verdict := \"DENY\"", "verdict := \"FAIL_CLOSED\" if closed",
                  "verdict := \"ALLOW\" if { not closed; input.OPERATION_EFFECT in menu }"]
    else:
        lines += ["menu := allowed", "default verdict := \"NO_RULE\"", "verdict := records.PROMOTION_ELIGIBILITY"]
    lines += ['plain := {"verdict": verdict, "menu": menu, "denied": denied, "required": required, "records": records, "matched": matched}',
              f"schema := {json.dumps(schema)}", "valid if json.match_schema(input, schema)[0]",
              'guarded := plain if valid else := {"verdict": "UNKNOWN_INPUT"}']
    return "\n".join(lines) + "\n"


def zen_graph(ir, known, name, schema):
    render = Zen(constants(ir))
    rows, fields = [], ("rule", "records", "allow", "require", "forbid")
    for number, rule in enumerate(ir["rules"]):
        rows.append({"_id": str(number), "when": render.test(rule["condition"]), "rule": json.dumps(rule["id"]), **effects(rule, render, known)})
    table = {"hitPolicy": "collect", "inputs": [{"id": "when", "name": "when"}], "outputs": [{"id": f, "field": f, "name": f} for f in fields],
             "rules": rows, "passThrough": True, "outputPath": "hits", "executionMode": "single"}
    steps = [("matched", "map(hits, #.rule)"), ("allowed", "flatMap(hits, #.allow)"), ("denied", "flatMap(hits, #.forbid)"),
             ("required", "flatMap(hits, #.require)"), ("all_records", "map(hits, #.records)")]
    if name == "device":
        steps += [("names", "map($.denied, #[0])"), ("closed", "some($.all_records, #.ADOPTION_STATUS == 'FAIL_CLOSED')"),
                  ("menu", "$.closed ? [] : filter($.allowed, not (# in $.names))"),
                  ("verdict", "$.closed ? 'FAIL_CLOSED' : OPERATION_EFFECT in $.menu ? 'ALLOW' : 'DENY'")]
    else:
        steps += [("menu", "$.allowed"), ("verdict", "len($.all_records) == 0 ? 'NO_RULE' : $.all_records[0].PROMOTION_ELIGIBILITY")]
    start = {"schema": json.dumps(schema)} if schema else {}
    nodes = [{"id": "in", "type": "inputNode", "name": "in", "content": start},
             {"id": "rules", "type": "decisionTableNode", "name": "rules", "content": table},
             {"id": "end", "type": "expressionNode", "name": "end", "content": {"expressions": [{"id": k, "key": k, "value": v} for k, v in steps]}},
             {"id": "out", "type": "outputNode", "name": "out", "content": {}}]
    edges = [{"id": a + b, "type": "edge", "sourceId": a, "targetId": b} for a, b in (("in", "rules"), ("rules", "end"), ("end", "out"))]
    return {"nodes": nodes, "edges": edges}


def tidy(answer):
    """Sets in one order. The order of matched rules is kept, because it is the explanation."""
    if set(answer) == {"verdict"}:
        return answer
    records = answer.get("records")
    if records is None:
        records = {k: v for row in answer["all_records"] for k, v in row.items()}
    unique = lambda rows: sorted({json.dumps(r) for r in rows})
    return {"verdict": answer["verdict"], "matched": answer["matched"], "records": records,
            **{k: unique(answer[k]) for k in ("menu", "denied", "required")}}


def reference_answer(engine, ir, name, facts):
    refusal = engine.DevicePolicyError if name == "device" else engine.SalesPolicyError
    try:
        if name == "device":
            names = {v: k for k, v in engine.FACT_SYMBOLS.items()}
            out = engine.decide({"schema": engine.REQUEST_SCHEMA, "request_id": "case", "facts": {names.get(k, k): v for k, v in facts.items()}})
            fired = [r for r in ir["rules"] if r["id"] in out["policy"]["matched_rules"]]
            records = {a["payload"]["items"][0]["name"]: a["payload"]["items"][1]["value"] for r in fired for a in r["actions"] if a["opcode"] == "RECORD"}
            return tidy({"verdict": out["decision"], "matched": out["policy"]["matched_rules"], "menu": out["allowed_menu"],
                         "denied": [[x, None] for x in out["denied"]], "required": out["policy"]["required"], "records": records})
        engine.decide(facts["SELECTED_PLAN"], facts["REQUESTED_PROMO"])  # checks the input
        out = engine._evaluate_policy(ir, engine._resolve_bindings(ir, facts))
        records = {k: v for k, v in out["records"].items() if k != "METERING_UNIT"}
        return tidy({"verdict": records.get("PROMOTION_ELIGIBILITY", "NO_RULE"), "matched": out["matched_rules"], "menu": out["allowed"],
                     "denied": [[x["opcode"], x["payload"]] for x in out["forbidden"]], "required": out["required"], "records": records})
    except (KeyError, refusal):
        return REFUSED


def cases(name):
    if name == "device":
        base = {"BLE_TRUST": "TRUSTED", "SCAN_TTL_SECONDS": 5, "WINDOW_SECONDS_OBSERVED": 10, "OPERATION_EFFECT": "BLE_SCAN", "LOCAL_AUTHORITY": True, "CONSENT": "GRANTED"}
        grid = [("TRUSTED", "UNTRUSTED", "UNKNOWN"), (0, 1, 10, 11, 5.0), (9, 10, 11), EFFECTS, (True, False), ("GRANTED", "DENIED", "MISSING")]
    else:
        base = {"SELECTED_PLAN": "saas-start", "REQUESTED_PROMO": "NOCC100"}
        grid = [("saas-start", "saas-business", "prepaid-actions", "on-premise"), ("", "NOCC100", "OTHER100", "NOCC1000")]
    certain = [dict(zip(base, row)) for row in itertools.product(*grid)]
    odd = [("missing", MISSING), ("null", None), ("other text", "OTHER"), ("number", 7), ("boolean", True), ("list", ["GRANTED"])]
    unsure = []
    for fact, (label, value) in itertools.product(base, odd):
        row = {**base, fact: value}
        numeric = label == "number" and isinstance(base[fact], int) and not isinstance(base[fact], bool)
        # None and another code are defined answers of the sales profile: no code, unknown code.
        defined = fact == "REQUESTED_PROMO" and label in ("null", "other text")
        if row != base and not numeric and not defined:
            unsure.append((f"{fact}: {label}", {k: v for k, v in row.items() if v is not MISSING}))
    return [("known", "", c) for c in certain] + [("uncertain", label, c) for label, c in unsure]


def schema_of(root, name, engine):
    if name == "device":
        facts = json.loads((root / "schemas/device-request.schema.json").read_text(encoding="utf-8"))["$defs"]["facts"]
        assert "$ref" not in json.dumps(facts), "the schema of the facts must stand alone"
        rename = engine.FACT_SYMBOLS
        return {"type": "object", "additionalProperties": False, "required": [rename[k] for k in facts["required"]],
                "properties": {rename[k]: v for k, v in facts["properties"].items()}}
    plans = [p["plan_id"] for p in engine.load_catalog()["plans"]]
    return {"type": "object", "additionalProperties": False, "required": ["SELECTED_PLAN", "REQUESTED_PROMO"],
            "properties": {"SELECTED_PLAN": {"type": "string", "enum": plans}, "REQUESTED_PROMO": {"type": "string", "pattern": "^[A-Z0-9_-]{0,64}$"}}}


def compare(root, opa, name):
    engine, ir = reference(root, name)
    rows, schema = cases(name), schema_of(root, name, engine)
    # The device engine reads an action payload as a plain name, the sales engine as a value.
    # REQUIRE LOCAL_AUTHORITY is therefore the name of a duty, not the value of the fact.
    known = set(constants(ir)) | set(rows[0][2] if name == "sales" else ())
    wanted = [reference_answer(engine, ir, name, facts) for _g, _l, facts in rows]
    answers = {}
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / "policy.rego").write_text(rego_policy(ir, known, name, schema))
        (Path(folder) / "cases.json").write_text(json.dumps({"cases": [f for _g, _l, f in rows]}))
        query = "[[p, g] | some c in data.cases; p := data.comparison.plain with input as c; g := data.comparison.guarded with input as c]"
        run = subprocess.run([opa, "eval", "--format", "json", "-d", folder, query], check=False, capture_output=True, text=True)
        if run.returncode:
            raise SystemExit(run.stdout + run.stderr)
        pairs = json.loads(run.stdout)["result"][0]["expressions"][0]["value"]
        assert len(pairs) == len(rows), "OPA skipped a case"
    answers["opa plain"], answers["opa guarded"] = ([tidy(p[k]) for p in pairs] for k in (0, 1))
    for mode, checked in (("plain", None), ("guarded", schema)):
        decision = zen.ZenEngine().create_decision(json.dumps(zen_graph(ir, known, name, checked)))
        found = []
        for _group, _label, facts in rows:
            try:
                found.append(tidy(decision.evaluate(facts)["result"]))
            except RuntimeError as error:
                # The input node "in" does nothing except the schema check.
                refused = checked and json.loads(str(error)).get("nodeId") == "in"
                found.append(REFUSED if refused else {"verdict": "ERROR"})
        answers["zen " + mode] = found
    result = {"rules": len(ir["rules"]), "reference_verdicts": {}, "engines": {}}
    for group in ("known", "uncertain"):
        chosen = [n for n, r in enumerate(rows) if r[0] == group]
        counts = {}
        for n in chosen:
            counts[wanted[n]["verdict"]] = counts.get(wanted[n]["verdict"], 0) + 1
        result["reference_verdicts"][group] = counts
        for label, found in answers.items():
            different = [n for n in chosen if found[n] != wanted[n]]
            result["engines"].setdefault(label, {})[group] = {
                "cases": len(chosen), "same": len(chosen) - len(different),
                "allowed_but_refused_by_reference": [rows[n][1] for n in chosen if wanted[n] == REFUSED and found[n]["verdict"] in ("ALLOW", "ELIGIBLE")],
                "different": [{"case": rows[n][1] or rows[n][2], "reference": wanted[n]["verdict"], "engine": found[n]["verdict"],
                               "matched": found[n].get("matched")} for n in different[:40]]}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--opa", type=Path, required=True)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    args = parser.parse_args()
    opa, root = str(args.opa.resolve()), args.root.resolve()
    version = subprocess.run([opa, "version"], capture_output=True, text=True, check=True).stdout.split()[1]
    result = {"schema": "policy-dsl.engine-comparison/v1", "engines": {"zen-engine": importlib.metadata.version("zen-engine"), "opa": version},
              "profiles": {name: compare(root, opa, name) for name in FILES}}
    args.result.write_text(json.dumps(result, indent=1) + "\n")
    for name, profile in result["profiles"].items():
        print(name, profile["reference_verdicts"])
        for label, groups in profile["engines"].items():
            print(" ", label, {g: f"{v['same']}/{v['cases']}" for g, v in groups.items()})


if __name__ == "__main__":
    main()
