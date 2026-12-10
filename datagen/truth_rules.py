"""Ground-truth next-stage eligibility, written independently of the app's rule engine.

Mirrors the default rules seeded in the app (plan.md section 9):
  SA -> SD : age >= 16, education >= 10, latest SA enrollment completed or dropped out, never in SD
  SD -> IH : latest SD enrollment completed with certification, age >= 18, never in IH
  SA -> IH : age >= 18, education >= 12, SA exited, never in SD or IH
"""
from __future__ import annotations

from datetime import date


def _age(dob: date, on: date) -> int:
    return on.year - dob.year - ((on.month, on.day) < (dob.month, dob.day))


def eligible_programs(v: dict, as_of: date) -> list[str]:
    age = _age(v["dob"], as_of)
    edu = v["education"]
    if edu == 111:  # ITI
        edu = 11
    ens = v["enrollments"]
    has = {e["program"] for e in ens}

    def latest(prog):
        lst = [e for e in ens if e["program"] == prog]
        return max(lst, key=lambda e: e["start"]) if lst else None

    out = []
    sa, sd = latest("SA"), latest("SD")
    if sa and age >= 16 and edu >= 10 and sa["status"] in ("completed", "dropped_out") and "SD" not in has:
        out.append("SD")
    if sd and sd["status"] == "completed" and sd["certified"] and age >= 18 and "IH" not in has:
        out.append("IH")
    elif sa and age >= 18 and edu >= 12 and sa["status"] in ("completed", "dropped_out") and not has & {"SD", "IH"}:
        out.append("IH")
    return out
