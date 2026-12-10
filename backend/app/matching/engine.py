"""Batch matching engine (plan 8.1-8.5).

`process_batch` links a set of freshly staged source records:
  1. store blocking keys, look up candidates that share a key
  2. score every (new, candidate) pair with explanations
  3. union-find over the auto-link edges, strongest first, in a content-defined order so the result
     does not depend on input order; a union is refused when any member pair hard-conflicts or scores
     below `cluster_conflict`, or when it would merge two existing masters (that needs a human)
  4. review-range edges between different clusters become match candidates (one per cluster pair)
  5. clusters are materialized: attached to their existing master or given a new one
"""
from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Callable, Iterable

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..models import Beneficiary, MatchCandidate, Portal, RecordBlockKey, SourceRecord, utcnow
from .blocking import block_keys, query_keys
from .config import load_config
from .masters import new_master, rebuild_master
from .scoring import PairScore, decide, score_pair

log = logging.getLogger("matching")


class NameFrequency:
    """records sharing a name key, cached per batch (used to down-weight common names)."""

    def __init__(self, db: Session):
        self.db = db
        self.cache: dict[str, int] = {}

    def __call__(self, key: str) -> int:
        if not key:
            return 0
        if key not in self.cache:
            self.cache[key] = self.db.scalar(select(func.count(SourceRecord.id)).where(SourceRecord.name_key == key)) or 0
        return self.cache[key]


class _UF:
    def __init__(self):
        self.parent: dict = {}

    def find(self, x):
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb, key=str)] = min(ra, rb, key=str)


def _content_key(r: SourceRecord, portal_codes: dict[int, str]) -> tuple:
    return (portal_codes.get(r.portal_id, ""), r.portal_record_id or "", r.content_hash or "")


def candidates_for(db: Session, n: dict, portal_code: str, exclude_ids: Iterable[int] = (), max_block: int = 400) -> set[int]:
    keys = query_keys(n, portal_code)
    if not keys:
        return set()
    rows = db.execute(select(RecordBlockKey.key, RecordBlockKey.source_record_id).where(RecordBlockKey.key.in_(keys))).all()
    by_key: dict[str, list[int]] = defaultdict(list)
    for k, rid in rows:
        by_key[k].append(rid)
    out: set[int] = set()
    for k, ids in by_key.items():
        if len(ids) > max_block and not k.startswith(("ph:", "em:", "aa:", "pid:")):
            continue
        out.update(ids)
    return out - set(exclude_ids)


def store_block_keys(db: Session, rec: SourceRecord, portal_code: str) -> None:
    for k in block_keys(rec.normalized_json, portal_code):
        db.add(RecordBlockKey(source_record_id=rec.id, key=k))


def _rejected_pairs(db: Session, ids: set[int]) -> set[frozenset]:
    rows = db.execute(select(MatchCandidate.record_a_id, MatchCandidate.record_b_id).where(
        MatchCandidate.status == "rejected",
        or_(MatchCandidate.record_a_id.in_(ids), MatchCandidate.record_b_id.in_(ids)))).all()
    return {frozenset((a, b)) for a, b in rows if b}


def process_batch(db: Session, record_ids: list[int], cfg: dict | None = None,
                  progress: Callable[[dict], None] | None = None) -> dict:
    cfg = cfg or load_config(db)
    t = cfg["thresholds"]
    max_block = cfg.get("blocking", {}).get("max_block_size", 400)
    portal_codes = {p.id: p.code for p in db.scalars(select(Portal))}
    stats = {"auto_linked": 0, "review": 0, "new_master": 0, "pairs_scored": 0}
    if not record_ids:
        return stats

    new = {r.id: r for r in db.scalars(select(SourceRecord).where(SourceRecord.id.in_(record_ids)))}
    for r in new.values():
        store_block_keys(db, r, portal_codes[r.portal_id])
    db.flush()

    # ---- candidate generation and scoring
    recs: dict[int, SourceRecord] = dict(new)
    scores: dict[frozenset, PairScore] = {}

    def get(rid: int) -> SourceRecord:
        if rid not in recs:
            recs[rid] = db.get(SourceRecord, rid)
        return recs[rid]

    def pair(a: int, b: int) -> PairScore:
        k = frozenset((a, b))
        if k not in scores:
            ra, rb = get(a), get(b)
            scores[k] = score_pair(ra.normalized_json, rb.normalized_json, cfg,
                                   portal_codes.get(ra.portal_id), portal_codes.get(rb.portal_id), freq)
            stats["pairs_scored"] += 1
        return scores[k]

    freq = NameFrequency(db)
    edges: list[tuple[int, int]] = []
    for i, r in enumerate(sorted(new.values(), key=lambda r: _content_key(r, portal_codes))):
        for c in sorted(candidates_for(db, r.normalized_json, portal_codes[r.portal_id], [r.id], max_block)):
            if c in new and frozenset((r.id, c)) in scores:
                continue
            pair(r.id, c)
            edges.append((r.id, c))
        if progress and i % 200 == 0:
            progress({"phase": "scoring", "scored": i})

    rejected = _rejected_pairs(db, set(recs))

    # ---- clustering. Existing records start in their master's cluster.
    uf = _UF()
    master_of_cluster: dict = {}
    for rid in list(recs):
        r = get(rid)
        node = f"M{r.master_id}" if (rid not in new and r.master_id) else f"R{rid}"
        uf.union(f"R{rid}", node)
    members: dict = defaultdict(set)
    for rid in list(recs):
        members[uf.find(f"R{rid}")].add(rid)
        r = get(rid)
        if rid not in new and r.master_id:
            master_of_cluster[uf.find(f"M{r.master_id}")] = r.master_id
    master_cache: dict[int, set[int]] = {}

    def cluster_members_full(root) -> set[int]:
        ids = set(members[root])
        mid = master_of_cluster.get(root)
        if mid:
            if mid not in master_cache:
                master_cache[mid] = set(db.scalars(select(SourceRecord.id).where(SourceRecord.master_id == mid)))
            ids |= master_cache[mid]
        return ids

    def ckey(rid: int) -> tuple:
        return _content_key(get(rid), portal_codes)

    ordered = sorted(edges, key=lambda e: (-scores[frozenset(e)].score, min(ckey(e[0]), ckey(e[1])),
                                           max(ckey(e[0]), ckey(e[1]))))
    review_edges: list[tuple[int, int, str | None]] = []
    for a, b in ordered:
        ps = scores[frozenset((a, b))]
        d = decide(ps, cfg)
        if frozenset((a, b)) in rejected:
            continue
        if d == "review":
            review_edges.append((a, b, None))
            continue
        if d != "auto":
            continue
        ra_, rb_ = uf.find(f"R{a}"), uf.find(f"R{b}")
        if ra_ == rb_:
            continue
        if master_of_cluster.get(ra_) and master_of_cluster.get(rb_):
            review_edges.append((a, b, "would_merge_masters"))
            continue
        ma, mb = cluster_members_full(ra_), cluster_members_full(rb_)
        blocked = None
        for x in ma:
            for y in mb:
                if frozenset((x, y)) in rejected:
                    blocked = "previously_rejected"
                    break
                ps2 = pair(x, y)
                if ps2.hard_conflict or ps2.household_guard or ps2.score < t["cluster_conflict"]:
                    blocked = "cluster_conflict"
                    break
            if blocked:
                break
        if blocked:
            if blocked != "previously_rejected":
                review_edges.append((a, b, blocked))
            continue
        m = master_of_cluster.pop(ra_, None) or master_of_cluster.pop(rb_, None)
        uf.union(ra_, rb_)
        root = uf.find(ra_)
        members[root] = members.pop(ra_, set()) | members.pop(rb_, set())
        if m:
            master_of_cluster[root] = m

    # ---- materialize clusters of new records
    clusters: dict = defaultdict(list)
    for rid in new:
        clusters[uf.find(f"R{rid}")].append(rid)
    touched: set[int] = set()
    for root in sorted(clusters, key=lambda k: min(ckey(x) for x in clusters[k])):
        rids = sorted(clusters[root], key=ckey)
        mid = master_of_cluster.get(root)
        if mid:
            for rid in rids:
                r = new[rid]
                r.master_id, r.match_status = mid, "auto_linked"
                r.confidence_note = "base_status=auto_linked"
                stats["auto_linked"] += 1
            touched.add(mid)
        else:
            b = new_master(db)
            for j, rid in enumerate(rids):
                r = new[rid]
                r.master_id = b.id
                r.match_status = "new_master" if j == 0 else "auto_linked"
                r.confidence_note = f"base_status={r.match_status}"
                stats["new_master" if j == 0 else "auto_linked"] += 1
            touched.add(b.id)
    db.flush()

    # ---- review candidates: one per (new record's cluster, other cluster), best edge wins
    best: dict[tuple, tuple] = {}
    for a, b, reason in review_edges:
        ra_, rb_ = uf.find(f"R{a}"), uf.find(f"R{b}")
        if ra_ == rb_:
            continue
        # record_a is the new record (or, between two new records, the one with the larger content key)
        if a in new and b in new:
            a, b = (a, b) if ckey(a) > ckey(b) else (b, a)
        elif b in new:
            a, b = b, a
        k = (uf.find(f"R{a}"), uf.find(f"R{b}"))
        ps = scores[frozenset((a, b))]
        if k not in best or ps.score > best[k][2].score:
            best[k] = (a, b, ps, reason)
    existing_pending = {(c.record_a_id, c.record_b_id) for c in db.scalars(
        select(MatchCandidate).where(MatchCandidate.record_a_id.in_(list(new))))}
    # a record already auto-linked into a cluster only keeps review candidates that were blocked
    # auto-links (conflicts) or that score in the auto range; others are look-alikes, not open questions
    linked = {rid for rid in new if len(members.get(uf.find(f"R{rid}"), ())) > 1
              or master_of_cluster.get(uf.find(f"R{rid}"))}
    per_record: dict[int, list] = defaultdict(list)
    for a, b, ps, reason in best.values():
        if (a, b) in existing_pending:
            continue
        if a in linked and reason is None and ps.score < t["auto"]:
            continue
        per_record[a].append((a, b, ps, reason))
    cap = t.get("max_review_per_record", 3)
    for a, lst in per_record.items():
        lst.sort(key=lambda x: (-x[2].score, ckey(x[1])))
        for a, b, ps, reason in lst[:cap]:
            rb = get(b)
            db.add(MatchCandidate(record_a_id=a, record_b_id=b, beneficiary_id=rb.master_id, score=ps.score,
                                  decision="review", status="pending", reason=reason, evidence=ps.evidence))
            new[a].match_status = "pending_review"
            stats["review"] += 1
    db.flush()

    for mid in touched:
        rebuild_master(db, db.get(Beneficiary, mid))
    db.flush()
    stats["masters_touched"] = len(touched)
    return stats


def preview_matches(db: Session, n: dict, portal_code: str, limit: int = 5) -> list[dict]:
    """Read-only matcher for the manual-entry "possible existing person" panel."""
    cfg = load_config(db)
    portal_codes = {p.id: p.code for p in db.scalars(select(Portal))}
    best: dict[int, tuple[PairScore, SourceRecord]] = {}
    freq = NameFrequency(db)
    for rid in candidates_for(db, n, portal_code, max_block=cfg.get("blocking", {}).get("max_block_size", 400)):
        r = db.get(SourceRecord, rid)
        if r is None or r.master_id is None:
            continue
        ps = score_pair(n, r.normalized_json, cfg, portal_code, portal_codes.get(r.portal_id), freq)
        if r.master_id not in best or ps.score > best[r.master_id][0].score:
            best[r.master_id] = (ps, r)
    out = []
    for mid, (ps, r) in sorted(best.items(), key=lambda kv: -kv[1][0].score)[:limit]:
        if ps.score < cfg["thresholds"]["review"] - 2:
            continue
        b = db.get(Beneficiary, mid)
        out.append({"beneficiary_id": mid, "nirmaan_id": b.nirmaan_id, "full_name": b.full_name,
                    "dob": b.dob.isoformat() if b.dob else None, "district": b.district, "state": b.state, "score": ps.score,
                    "decision": decide(ps, cfg), "evidence": ps.evidence})
    return out


def resolve_candidate(db: Session, cand: MatchCandidate, decision: str, user_id: int | None) -> dict:
    """Review-queue decision: same | different | skip."""
    from ..audit import audit
    from .masters import merge, refresh_record_statuses

    if cand.status != "pending":
        raise ValueError("candidate already resolved")
    if decision == "skip":
        audit(db, user_id, "review_skip", "match_candidate", cand.id)
        return {"status": "pending"}
    ra = db.get(SourceRecord, cand.record_a_id)
    rb = db.get(SourceRecord, cand.record_b_id) if cand.record_b_id else None
    target = rb.master_id if rb else cand.beneficiary_id
    cand.reviewed_by, cand.reviewed_at = user_id, utcnow()
    result: dict = {}
    if decision == "same":
        cand.status = "confirmed"
        if ra.master_id != target:
            # merge the newer master into the older one so the older Nirmaan ID survives
            frm, into = (ra.master_id, target) if ra.master_id > target else (target, ra.master_id)
            mlog = merge(db, frm, into, user_id, reason=f"review candidate {cand.id}")
            cand.reason = (cand.reason or "") + f"|merge_log:{mlog.id}"
            result["merge_log_id"] = mlog.id
            result["beneficiary_id"] = into
        ra.match_status = "linked_manual"
        audit(db, user_id, "review_same", "match_candidate", cand.id, {"score": cand.score})
    elif decision == "different":
        cand.status = "rejected"
        refresh_record_statuses(db, [ra.id])
        audit(db, user_id, "review_different", "match_candidate", cand.id, {"score": cand.score})
    else:
        raise ValueError("decision must be same, different or skip")
    db.flush()
    refresh_record_statuses(db, [ra.id])
    if decision == "same":
        ra.match_status = "linked_manual"
    result["status"] = cand.status
    return result
