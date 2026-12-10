"""Evaluation harness (plan 12.8): load synthetic data through the real pipeline and score it against truth.

    python -m datagen.evaluate --data datagen/out --report docs/MATCHING_REPORT.md [--gate]

Builds a fresh SQLite database in a temporary directory (or uses --db), so it never touches the dev DB.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import tempfile
import time
from collections import Counter, defaultdict
from datetime import datetime
from math import comb
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

TARGETS = {
    "auto_precision": 0.99,
    "recall_auto_review": 0.92,
    "sibling_twin_auto_merges": 0,
    "review_queue_pct": 12.0,
    "suggestion_precision": 0.90,
    "suggestion_recall": 0.90,
}


def _setup_db(db_url: str | None, tmp: str, as_of: str) -> str:
    os.environ["RUN_WORKER"] = "false"
    os.environ["AS_OF_DATE"] = as_of
    url = db_url or f"sqlite:///{tmp}/eval.db"
    os.environ["DATABASE_URL"] = url
    from app import db as dbmod
    from app.config import get_settings

    get_settings.cache_clear()
    dbmod.configure(url)
    return url


def load(data: Path, db_url: str | None = None, keep_db: bool = False) -> tuple[object, dict]:
    stats = json.loads((data / "truth" / "stats.json").read_text())
    tmp = tempfile.mkdtemp(prefix="nirmaan-eval-")
    _setup_db(db_url, tmp, stats["as_of"])
    from app import db as dbmod
    from app.db import Base
    from app.ingest.loader import load_directory
    from app.seed import seed_reference

    Base.metadata.drop_all(dbmod.engine)
    Base.metadata.create_all(dbmod.engine)
    s = dbmod.SessionLocal()
    seed_reference(s)
    t0 = time.time()
    load_directory(s, data)
    load_secs = time.time() - t0
    try:
        from app.eligibility.engine import refresh_suggestions

        refresh_suggestions(s)
    except ModuleNotFoundError:
        pass
    return s, {"load_seconds": round(load_secs, 1)}


class UF:
    def __init__(self):
        self.p = {}

    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        self.p[self.find(a)] = self.find(b)


def pairwise(clusters: dict, person_of: dict) -> dict:
    """clusters: record -> cluster id. Precision/recall over record pairs (truth persons only)."""
    by_cluster = defaultdict(list)
    for r, c in clusters.items():
        if person_of.get(r):
            by_cluster[c].append(r)
    by_person = Counter(person_of[r] for r in clusters if person_of.get(r))
    pred = sum(comb(len(v), 2) for v in by_cluster.values())
    tp = 0
    for v in by_cluster.values():
        cnt = Counter(person_of[r] for r in v)
        tp += sum(comb(n, 2) for n in cnt.values())
    true = sum(comb(n, 2) for n in by_person.values())
    p = tp / pred if pred else 1.0
    rc = tp / true if true else 1.0
    f1 = 2 * p * rc / (p + rc) if p + rc else 0.0
    return {"precision": p, "recall": rc, "f1": f1, "tp": tp, "predicted_pairs": pred, "true_pairs": true}


def evaluate(s, data: Path) -> dict:
    from sqlalchemy import select

    from app.models import Beneficiary, MatchCandidate, NextStageSuggestion, Portal, Program, SourceRecord

    persons = {r["person_id"]: r for r in csv.DictReader(open(data / "truth" / "persons.csv"))}
    truth = {(r["portal"], r["portal_record_id"]): r["person_id"]
             for r in csv.DictReader(open(data / "truth" / "source_to_person.csv"))}
    portal_code = {p.id: p.code for p in s.scalars(select(Portal))}
    recs = list(s.scalars(select(SourceRecord)))
    person_of = {r.id: truth.get((portal_code[r.portal_id], r.portal_record_id)) for r in recs}
    auto_clusters = {r.id: r.master_id for r in recs}
    m_auto = pairwise(auto_clusters, person_of)

    cands = list(s.scalars(select(MatchCandidate).where(MatchCandidate.status == "pending")))
    rec_by_id = {r.id: r for r in recs}
    uf = UF()
    true_cands = 0
    for c in cands:
        pa, pb = person_of.get(c.record_a_id), person_of.get(c.record_b_id)
        if pa and pa == pb:
            true_cands += 1
            uf.union(rec_by_id[c.record_a_id].master_id, rec_by_id[c.record_b_id].master_id)
    review_clusters = {r: uf.find(m) for r, m in auto_clusters.items()}
    m_review = pairwise(review_clusters, person_of)

    # false merges by trap type
    by_master = defaultdict(list)
    for r in recs:
        if person_of.get(r.id):
            by_master[r.master_id].append(person_of[r.id])
    trap = Counter()
    false_pairs = set()
    for mid, ps in by_master.items():
        uniq = sorted(set(ps))
        for i in range(len(uniq)):
            for j in range(i + 1, len(uniq)):
                a, b = persons[uniq[i]], persons[uniq[j]]
                false_pairs.add((a["person_id"], b["person_id"]))
                if a["twin_of"] == b["person_id"]:
                    trap["twin"] += 1
                elif a["household_id"] and a["household_id"] == b["household_id"]:
                    trap["sibling"] += 1
                elif a["name_group"] and a["name_group"] == b["name_group"]:
                    trap["same_name"] += 1
                else:
                    trap["other"] += 1
    n_truth_records = sum(1 for r in recs if person_of.get(r.id))
    review_pct = 100.0 * len(cands) / max(1, len(recs))

    # missed links by planted category (records of the same person left in different clusters after review)
    missed = Counter()
    per_person_clusters = defaultdict(set)
    for r in recs:
        if person_of.get(r.id):
            per_person_clusters[person_of[r.id]].add(review_clusters[r.id])
    for pid, cl in per_person_clusters.items():
        if len(cl) > 1:
            tags = persons[pid]["tags"].split(";")
            for t in tags:
                if t in ("phone_changed", "no_contact_overlap", "married_name_change", "duplicate_in_portal"):
                    missed[t] += 1
            missed["people_split"] += 1

    sugg_metrics = suggestion_metrics(s, persons, truth, portal_code)
    status_counts = Counter(r.match_status for r in recs)
    return {
        "records": len(recs),
        "records_with_truth": n_truth_records,
        "masters": s.query(Beneficiary).filter(Beneficiary.status == "active").count(),
        "true_people_loaded": len({p for p in person_of.values() if p}),
        "auto": m_auto,
        "auto_plus_review": m_review,
        "false_merges_by_trap": dict(trap),
        "sibling_twin_auto_merges": trap["sibling"] + trap["twin"],
        "review_queue": len(cands),
        "review_queue_pct": review_pct,
        "review_true_match_pct": 100.0 * true_cands / len(cands) if cands else 0.0,
        "match_status": dict(status_counts),
        "missed_links": dict(missed),
        "suggestions": sugg_metrics,
    }


def suggestion_metrics(s, persons: dict, truth: dict, portal_code: dict) -> dict:
    from sqlalchemy import select

    from app.models import Beneficiary, NextStageSuggestion, Program, SourceRecord

    progs = {p.id: p.code for p in s.scalars(select(Program))}
    by_master = defaultdict(list)
    for r in s.scalars(select(SourceRecord)):
        pid = truth.get((portal_code[r.portal_id], r.portal_record_id))
        if pid:
            by_master[r.master_id].append(pid)
    master_person = {mid: Counter(ps).most_common(1)[0][0] for mid, ps in by_master.items()}
    hits, fps, n = set(), 0, 0
    for sg in s.scalars(select(NextStageSuggestion).where(NextStageSuggestion.status == "open")):
        b = s.get(Beneficiary, sg.beneficiary_id)
        if b.status != "active":
            continue
        n += 1
        pid = master_person.get(sg.beneficiary_id)
        prog = progs[sg.to_program_id]
        if pid and prog in persons[pid]["eligible_for"].split(";") and (pid, prog) not in hits:
            hits.add((pid, prog))
        else:
            fps += 1
    truth_pairs = {(pid, e) for pid, p in persons.items() for e in p["eligible_for"].split(";") if e}
    return {
        "suggestions": n,
        "true_eligible": len(truth_pairs),
        "precision": len(hits) / n if n else 0.0,
        "recall": len(hits) / len(truth_pairs) if truth_pairs else 1.0,
        "false_positives": fps,
    }


def oracle_review(s, data: Path) -> dict:
    """Resolve the review queue the way a perfect reviewer would, through the real review code path."""
    from sqlalchemy import select

    from app.eligibility.engine import refresh_suggestions
    from app.matching.engine import resolve_candidate
    from app.models import MatchCandidate, Portal, SourceRecord

    truth = {(r["portal"], r["portal_record_id"]): r["person_id"]
             for r in csv.DictReader(open(data / "truth" / "source_to_person.csv"))}
    pc = {p.id: p.code for p in s.scalars(select(Portal))}
    done = Counter()
    while True:
        c = s.scalars(select(MatchCandidate).where(MatchCandidate.status == "pending").order_by(MatchCandidate.id)).first()
        if c is None:
            break
        ra, rb = s.get(SourceRecord, c.record_a_id), s.get(SourceRecord, c.record_b_id)
        pa = truth.get((pc[ra.portal_id], ra.portal_record_id))
        pb = truth.get((pc[rb.portal_id], rb.portal_record_id))
        decision = "same" if pa and pa == pb else "different"
        try:
            resolve_candidate(s, c, decision, None)
            done[decision] += 1
        except ValueError:
            c.status = "rejected"
            done["skipped_conflict"] += 1
        s.flush()
    s.commit()
    refresh_suggestions(s)
    return dict(done)


def gate(m: dict) -> list[str]:
    fails = []
    if m["auto"]["precision"] < TARGETS["auto_precision"]:
        fails.append(f"auto-link precision {m['auto']['precision']:.4f} < {TARGETS['auto_precision']}")
    if m["auto_plus_review"]["recall"] < TARGETS["recall_auto_review"]:
        fails.append(f"recall (auto+review) {m['auto_plus_review']['recall']:.4f} < {TARGETS['recall_auto_review']}")
    if m["sibling_twin_auto_merges"] > TARGETS["sibling_twin_auto_merges"]:
        fails.append(f"sibling/twin auto-merges {m['sibling_twin_auto_merges']} > 0")
    if m["review_queue_pct"] >= TARGETS["review_queue_pct"]:
        fails.append(f"review queue {m['review_queue_pct']:.1f}% >= {TARGETS['review_queue_pct']}%")
    sg = m.get("suggestions_after_review") or {}
    if sg:
        if sg["precision"] < TARGETS["suggestion_precision"]:
            fails.append(f"suggestion precision {sg['precision']:.3f} < {TARGETS['suggestion_precision']}")
        if sg["recall"] < TARGETS["suggestion_recall"]:
            fails.append(f"suggestion recall {sg['recall']:.3f} < {TARGETS['suggestion_recall']}")
    return fails


def report(m: dict, extra: dict, data: Path, fails: list[str]) -> str:
    from app.matching.config import load_config

    cfg = load_config()
    stats = json.loads((data / "truth" / "stats.json").read_text())
    ok = lambda b: "PASS" if b else "FAIL"  # noqa: E731
    a, r = m["auto"], m["auto_plus_review"]
    sg = m.get("suggestions_after_review") or {}
    sg0 = m.get("suggestions") or {}
    lines = [
        "# Matching quality report",
        "",
        f"Generated {datetime.now().strftime('%Y-%m-%d %H:%M')} by `python -m datagen.evaluate` on `{data}` "
        f"({stats['people']} synthetic people, {stats['source_records']} portal rows, timeline as of {stats['as_of']}). "
        f"Loaded through the real spreadsheet pipeline in {extra['load_seconds']}s.",
        "",
        f"**Quality gate: {'PASS' if not fails else 'FAIL'}**",
        "",
        "## Targets (plan 12.8)",
        "",
        "| Metric | Target | Actual | |",
        "|---|---|---|---|",
        f"| Auto-link pairwise precision | >= {TARGETS['auto_precision']} | {a['precision']:.4f} | {ok(a['precision'] >= TARGETS['auto_precision'])} |",
        f"| Recall, auto + review queue | >= {TARGETS['recall_auto_review']} | {r['recall']:.4f} | {ok(r['recall'] >= TARGETS['recall_auto_review'])} |",
        f"| Sibling / twin auto-merges | 0 | {m['sibling_twin_auto_merges']} | {ok(m['sibling_twin_auto_merges'] == 0)} |",
        f"| Review queue size (% of records) | < {TARGETS['review_queue_pct']}% | {m['review_queue_pct']:.1f}% ({m['review_queue']}) | {ok(m['review_queue_pct'] < TARGETS['review_queue_pct'])} |",
    ]
    if sg:
        lines += [
            f"| Next-stage suggestion precision | >= {TARGETS['suggestion_precision']} | {sg['precision']:.3f} | {ok(sg['precision'] >= TARGETS['suggestion_precision'])} |",
            f"| Next-stage suggestion recall | >= {TARGETS['suggestion_recall']} | {sg['recall']:.3f} | {ok(sg['recall'] >= TARGETS['suggestion_recall'])} |",
        ]
    lines += [
        "",
        "## Pairwise linkage",
        "",
        "| | Precision | Recall | F1 | True pairs found | Predicted pairs | True pairs |",
        "|---|---|---|---|---|---|---|",
        f"| (a) Auto-links only | {a['precision']:.4f} | {a['recall']:.4f} | {a['f1']:.4f} | {a['tp']} | {a['predicted_pairs']} | {a['true_pairs']} |",
        f"| (b) Auto + confirmed review queue | {r['precision']:.4f} | {r['recall']:.4f} | {r['f1']:.4f} | {r['tp']} | {r['predicted_pairs']} | {r['true_pairs']} |",
        "",
        "(b) assumes a reviewer confirms every queued pair that is truly the same person and rejects the rest.",
        "",
        "## False merges (auto-links joining different people), by trap type",
        "",
        "| Trap | Person pairs wrongly merged |",
        "|---|---|",
    ]
    for k in ("sibling", "twin", "same_name", "other"):
        lines.append(f"| {k} | {m['false_merges_by_trap'].get(k, 0)} |")
    lines += [
        "",
        "## Review queue",
        "",
        f"- Pending candidates: **{m['review_queue']}** ({m['review_queue_pct']:.1f}% of {m['records']} staged records)",
        f"- Share of queued pairs that are truly the same person: **{m['review_true_match_pct']:.1f}%**",
        "",
        "## Records and masters",
        "",
        f"- Staged source records: {m['records']} ({m['records_with_truth']} with a true person; the rest are junk rows that passed validation)",
        f"- Master beneficiaries: {m['masters']} (true people loaded: {m['true_people_loaded']})",
        f"- Match status: " + ", ".join(f"{k} {v}" for k, v in sorted(m["match_status"].items())),
        f"- People still split after review, by planted tag: " + (", ".join(f"{k} {v}" for k, v in sorted(m["missed_links"].items())) or "none"),
        "",
    ]
    if sg:
        lines += [
            "## Next-stage suggestions",
            "",
            f"Ground-truth eligible (person, program) pairs: {sg['true_eligible']}.",
            "",
            "| | Open suggestions | Precision | Recall | False positives |",
            "|---|---|---|---|---|",
            f"| Before review (auto-links only) | {sg0['suggestions']} | {sg0['precision']:.3f} | {sg0['recall']:.3f} | {sg0['false_positives']} |",
            f"| After the review queue is resolved | {sg['suggestions']} | {sg['precision']:.3f} | {sg['recall']:.3f} | {sg['false_positives']} |",
            "",
            "Before review, false positives are people whose records still sit in two masters awaiting review "
            "(e.g. the school master is suggested for skilling while the skills record is a separate master). "
            f"The review queue was resolved by an oracle reviewer through the real merge code: {m.get('oracle_review')}.",
            "",
        ]
    lines += [
        "## Configuration used",
        "",
        f"- Thresholds: auto >= {cfg['thresholds']['auto']}, review >= {cfg['thresholds']['review']}, cluster conflict < {cfg['thresholds']['cluster_conflict']}",
        "- Weights: " + ", ".join(f"`{k}` {v:+g}" for k, v in cfg["weights"].items()),
        "",
    ]
    if fails:
        lines += ["## Gate failures", ""] + [f"- {f}" for f in fails] + [""]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(REPO / "datagen" / "out"))
    ap.add_argument("--report", default=None)
    ap.add_argument("--gate", action="store_true", help="exit non-zero if targets regress")
    ap.add_argument("--db", default=None, help="database URL (default: temporary SQLite)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    data = Path(args.data)
    s, extra = load(data, args.db)
    m = evaluate(s, data)
    m["oracle_review"] = oracle_review(s, data)
    persons = {r["person_id"]: r for r in csv.DictReader(open(data / "truth" / "persons.csv"))}
    truth = {(r["portal"], r["portal_record_id"]): r["person_id"]
             for r in csv.DictReader(open(data / "truth" / "source_to_person.csv"))}
    from sqlalchemy import select

    from app.models import Portal

    m["suggestions_after_review"] = suggestion_metrics(s, persons, truth, {p.id: p.code for p in s.scalars(select(Portal))})
    fails = gate(m)
    if args.json:
        print(json.dumps(m, indent=2, default=str))
    else:
        print(json.dumps({"auto": m["auto"], "auto_plus_review": m["auto_plus_review"],
                          "false_merges_by_trap": m["false_merges_by_trap"], "review_queue_pct": m["review_queue_pct"],
                          "review_true_match_pct": m["review_true_match_pct"], "missed": m["missed_links"],
                          "suggestions": m["suggestions"], "suggestions_after_review": m["suggestions_after_review"],
                          "oracle_review": m["oracle_review"]}, indent=2))
    if args.report:
        Path(args.report).write_text(report(m, extra, data, fails))
    if fails:
        print("QUALITY GATE FAILED:\n  " + "\n  ".join(fails))
        return 1 if args.gate else 0
    print("QUALITY GATE PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
