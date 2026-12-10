"""A small, safe evaluator for JSON eligibility rules (no eval).

Rule grammar:
    {"all": [rule, ...]} | {"any": [rule, ...]} | {"not": rule} | leaf
    leaf = {"field": <path>, "op": <op>, "value": <json>}

Fields (see `build_context`): age, education_ordinal, district, state, gender, has_enrollment_in, certified,
current_enrollment.{status,months_since_exit,start_date,exit_date,program_data.<key>},
enrollment.<CODE>.{status,months_since_exit,certified,program_data.<key>}, months_since_exit.
"""
from __future__ import annotations

from typing import Any

OPS = {"==", "!=", ">", ">=", "<", "<=", "in", "not_in", "contains", "not", "has", "exists", "not_exists", "between"}
TOP_FIELDS = {"age", "education_ordinal", "district", "state", "gender", "has_enrollment_in", "certified", "months_since_exit",
              "village", "dob_precision"}
PREFIXES = ("current_enrollment.", "enrollment.")


class RuleError(ValueError):
    pass


def validate(rule: Any, path: str = "rule") -> None:
    if not isinstance(rule, dict) or not rule:
        raise RuleError(f"{path}: must be a non-empty object")
    if "all" in rule or "any" in rule:
        key = "all" if "all" in rule else "any"
        if not isinstance(rule[key], list) or not rule[key]:
            raise RuleError(f"{path}.{key}: must be a non-empty list")
        for i, r in enumerate(rule[key]):
            validate(r, f"{path}.{key}[{i}]")
        return
    if "not" in rule and "field" not in rule:
        validate(rule["not"], f"{path}.not")
        return
    if "field" not in rule or "op" not in rule:
        raise RuleError(f"{path}: leaf needs 'field' and 'op'")
    f, op = rule["field"], rule["op"]
    if not isinstance(f, str) or not (f in TOP_FIELDS or f.startswith(PREFIXES)):
        raise RuleError(f"{path}: unknown field '{f}'")
    if op not in OPS:
        raise RuleError(f"{path}: unknown op '{op}' (allowed: {sorted(OPS)})")
    if op not in ("exists", "not_exists") and "value" not in rule:
        raise RuleError(f"{path}: op '{op}' needs a 'value'")
    if op in ("in", "not_in") and not isinstance(rule["value"], list):
        raise RuleError(f"{path}: op '{op}' needs a list value")
    if op == "between" and not (isinstance(rule["value"], list) and len(rule["value"]) == 2):
        raise RuleError(f"{path}: op 'between' needs [low, high]")


def resolve(ctx: dict, path: str) -> Any:
    cur: Any = ctx
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
        if cur is None:
            return None
    return cur


def _cmp(actual, op, value) -> bool:
    if op == "exists":
        return actual is not None
    if op == "not_exists":
        return actual is None
    if op in ("not", "has", "contains"):
        coll = actual or []
        hit = value in coll if not isinstance(coll, str) else str(value) in coll
        return not hit if op == "not" else hit
    if op == "in":
        return actual in value
    if op == "not_in":
        return actual not in value
    if actual is None:
        return False
    try:
        if op == "==":
            return actual == value
        if op == "!=":
            return actual != value
        if op == ">":
            return actual > value
        if op == ">=":
            return actual >= value
        if op == "<":
            return actual < value
        if op == "<=":
            return actual <= value
        if op == "between":
            return value[0] <= actual <= value[1]
    except TypeError:
        return False
    return False


def evaluate(rule: dict, ctx: dict, trace: list | None = None) -> bool:
    if "all" in rule:
        res = [evaluate(r, ctx, trace) for r in rule["all"]]  # evaluate every leaf so the trace is complete
        return all(res)
    if "any" in rule:
        res = [evaluate(r, ctx, trace) for r in rule["any"]]
        return any(res)
    if "not" in rule and "field" not in rule:
        return not evaluate(rule["not"], ctx, trace)
    actual = resolve(ctx, rule["field"])
    ok = _cmp(actual, rule["op"], rule.get("value"))
    if trace is not None:
        a = sorted(actual) if isinstance(actual, (set, frozenset)) else actual
        trace.append({"field": rule["field"], "op": rule["op"], "value": rule.get("value"), "actual": a, "passed": ok})
    return ok
