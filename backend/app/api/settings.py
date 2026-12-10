"""Settings: programs and portals (with API key rotation), matching thresholds/weights, column mappings."""
from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import audit
from ..db import get_db
from ..matching.config import load_config, save_overrides
from ..models import AppSetting, AppUser, ColumnMapping, Portal, Program
from ..normalize.record import CANONICAL_FIELDS
from ..security import admin_required, hash_api_key
from .common import iso

router = APIRouter(tags=["settings"])


@router.get("/api/settings/programs")
def programs(db: Session = Depends(get_db), _: AppUser = Depends(admin_required)):
    portals = {p.id: p for p in db.scalars(select(Portal))}
    return {
        "programs": [{"id": p.id, "code": p.code, "name": p.name, "stage_order": p.stage_order, "description": p.description,
                      "portal": portals[p.portal_id].code if p.portal_id in portals else None}
                     for p in db.scalars(select(Program).order_by(Program.stage_order))],
        "portals": [{"id": p.id, "code": p.code, "name": p.name, "id_prefix": p.id_prefix, "field_schema": p.field_schema,
                     "has_api_key": bool(p.api_key_hash)} for p in portals.values()],
    }


class ProgramIn(BaseModel):
    name: str | None = None
    description: str | None = None


@router.put("/api/settings/programs/{pid}")
def update_program(pid: int, body: ProgramIn, db: Session = Depends(get_db), user: AppUser = Depends(admin_required)):
    p = db.get(Program, pid)
    if p is None:
        raise HTTPException(404)
    if body.name:
        p.name = body.name
    if body.description is not None:
        p.description = body.description
    audit(db, user.id, "update_program", "program", p.id, body.model_dump(exclude_none=True))
    db.commit()
    return {"ok": True}


@router.post("/api/settings/portals/{code}/rotate-key")
def rotate_key(code: str, db: Session = Depends(get_db), user: AppUser = Depends(admin_required)):
    p = db.scalars(select(Portal).where(Portal.code == code.upper())).one_or_none()
    if p is None:
        raise HTTPException(404)
    key = f"{p.code.lower()}-{secrets.token_urlsafe(24)}"
    p.api_key_hash = hash_api_key(key)
    audit(db, user.id, "rotate_api_key", "portal", p.id, None)
    db.commit()
    return {"portal": p.code, "api_key": key, "note": "Shown once. Only a hash is stored."}


@router.get("/api/settings/matching")
def matching(db: Session = Depends(get_db), _: AppUser = Depends(admin_required)):
    cfg = load_config(db)
    row = db.get(AppSetting, "matching")
    return {"thresholds": cfg["thresholds"], "weights": cfg["weights"], "guards": cfg.get("guards", {}),
            "overrides": (row.value if row else {}) or {}}


class MatchingIn(BaseModel):
    thresholds: dict[str, float] | None = None
    weights: dict[str, float] | None = None
    guards: dict[str, float] | None = None


@router.put("/api/settings/matching")
def update_matching(body: MatchingIn, db: Session = Depends(get_db), user: AppUser = Depends(admin_required)):
    current = load_config(db)
    patch = body.model_dump(exclude_none=True)
    for section, vals in patch.items():
        unknown = set(vals) - set(current.get(section, {}))
        if unknown:
            raise HTTPException(422, f"unknown {section}: {sorted(unknown)}")
    th = {**current["thresholds"], **patch.get("thresholds", {})}
    if not th["review"] < th["auto"]:
        raise HTTPException(422, "review threshold must be below the auto-link threshold")
    cfg = save_overrides(db, patch)
    audit(db, user.id, "update_matching", "app_setting", "matching", patch)
    db.commit()
    return {"thresholds": cfg["thresholds"], "weights": cfg["weights"], "guards": cfg.get("guards", {}),
            "note": "Applies to records ingested from now on; existing links are not recomputed."}


@router.delete("/api/settings/matching")
def reset_matching(db: Session = Depends(get_db), user: AppUser = Depends(admin_required)):
    row = db.get(AppSetting, "matching")
    if row:
        db.delete(row)
    audit(db, user.id, "update_matching", "app_setting", "matching", {"reset": True})
    db.commit()
    return {"ok": True}


@router.get("/api/settings/mappings")
def mappings(db: Session = Depends(get_db), _: AppUser = Depends(admin_required)):
    portals = {p.id: p.code for p in db.scalars(select(Portal))}
    return {"canonical_fields": CANONICAL_FIELDS,
            "mappings": [{"id": m.id, "portal": portals.get(m.portal_id), "name": m.name, "mapping": m.mapping_json,
                          "created_at": iso(getattr(m, "created_at", None))}
                         for m in db.scalars(select(ColumnMapping).order_by(ColumnMapping.portal_id, ColumnMapping.id))]}


class MappingIn(BaseModel):
    name: str | None = None
    mapping: dict[str, str | None] | None = None


@router.put("/api/settings/mappings/{mid}")
def update_mapping(mid: int, body: MappingIn, db: Session = Depends(get_db), user: AppUser = Depends(admin_required)):
    m = db.get(ColumnMapping, mid)
    if m is None:
        raise HTTPException(404)
    if body.mapping is not None:
        bad = {v for v in body.mapping.values() if v and v not in CANONICAL_FIELDS}
        if bad:
            raise HTTPException(422, f"unknown fields: {sorted(bad)}")
        m.mapping_json = body.mapping
    if body.name:
        m.name = body.name
    audit(db, user.id, "update_mapping", "column_mapping", m.id, None)
    db.commit()
    return {"ok": True}


@router.delete("/api/settings/mappings/{mid}")
def delete_mapping(mid: int, db: Session = Depends(get_db), user: AppUser = Depends(admin_required)):
    m = db.get(ColumnMapping, mid)
    if m is None:
        raise HTTPException(404)
    db.delete(m)
    audit(db, user.id, "delete_mapping", "column_mapping", mid, None)
    db.commit()
    return {"ok": True}
