"""Shared SQL definition for the `geo_state_program_agg` view and `state_aliases` helpers."""
from __future__ import annotations

from sqlalchemy import inspect, text
from sqlalchemy.orm import Session


def geo_view_sql(is_pg: bool) -> str:
    school_expr = "(e.program_data->>'school_name')" if is_pg else "json_extract(e.program_data, '$.school_name')"
    return f"""
    SELECT
        COALESCE(sa.canonical_state, NULLIF(TRIM(cb.state), ''), 'Unknown') AS state,
        p.code AS program_code,
        p.name AS program_name,
        COUNT(DISTINCT cb.id) AS total_beneficiaries,
        COUNT(DISTINCT CASE
            WHEN pr.id IS NOT NULL AND pr.status = 'active' THEN 'proj:' || CAST(pr.id AS TEXT)
            WHEN pr.id IS NULL AND NULLIF(TRIM(e.project_name), '') IS NOT NULL AND e.status = 'active'
                THEN 'pname:' || TRIM(e.project_name)
        END) AS active_projects,
        COUNT(DISTINCT CASE
            WHEN p.code = 'SA' AND NULLIF(TRIM({school_expr}), '') IS NOT NULL
                THEN TRIM({school_expr})
        END) AS schools_adopted,
        COALESCE(SUM(CASE
            WHEN COALESCE(ms.cnt, 0) > COALESCE(ev.cnt, 0) THEN COALESCE(ms.cnt, 0)
            ELSE COALESCE(ev.cnt, 0)
        END), 0) AS milestones_completed,
        COUNT(DISTINCT NULLIF(TRIM(cb.district), '')) AS districts_covered
    FROM enrollment e
    JOIN program p ON p.id = e.program_id
    LEFT JOIN identity_links il
        ON il.source_db = e.source_db AND il.source_id = e.source_id
    JOIN beneficiary b ON b.id = e.beneficiary_id
    JOIN beneficiary cb ON cb.id = COALESCE(il.canonical_beneficiary_id, b.merged_into_id, b.id)
    LEFT JOIN state_aliases sa ON sa.alias = LOWER(TRIM(COALESCE(cb.state, '')))
    LEFT JOIN projects pr ON pr.id = e.project_id
    LEFT JOIN (
        SELECT enrollment_id, COUNT(*) AS cnt
        FROM milestones
        WHERE event_type IN ('completed', 'certified', 'placed')
        GROUP BY enrollment_id
    ) ms ON ms.enrollment_id = e.id
    LEFT JOIN (
        SELECT enrollment_id, COUNT(*) AS cnt
        FROM event
        WHERE enrollment_id IS NOT NULL AND type IN ('completed', 'certified', 'placed')
        GROUP BY enrollment_id
    ) ev ON ev.enrollment_id = e.id
    WHERE cb.status = 'active'
      AND NULLIF(TRIM(COALESCE(sa.canonical_state, cb.state, '')), '') IS NOT NULL
    GROUP BY
        COALESCE(sa.canonical_state, NULLIF(TRIM(cb.state), ''), 'Unknown'),
        p.code,
        p.name
    """


def ensure_geo_view(db: Session) -> None:
    """Create `geo_state_program_agg` if missing (e.g. in-memory/create_all test DBs)."""
    bind = db.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    views = set(inspect(bind).get_view_names())
    if "geo_state_program_agg" not in views:
        if is_pg:
            db.execute(text(f"CREATE OR REPLACE VIEW geo_state_program_agg AS {geo_view_sql(True)}"))
        else:
            db.execute(text(f"CREATE VIEW IF NOT EXISTS geo_state_program_agg AS {geo_view_sql(False)}"))
        db.commit()

