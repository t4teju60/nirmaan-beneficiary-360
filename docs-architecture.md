# Architecture decisions – Nirmaan Beneficiary 360

## Context
Nirmaan interventions are currently managed independently. The platform needs a longitudinal beneficiary record and a transparent way to identify potential next-stage support.

## Logical components

```mermaid
flowchart TB
  UI[Next.js web app] --> API[NestJS REST API]
  API --> AUTH[JWT authentication / role checks]
  API --> ID[Beneficiary identity module]
  API --> PROG[Program catalog]
  API --> ENR[Enrollment module]
  API --> LIFE[Lifecycle event history]
  API --> RULE[Eligibility evaluator]
  API --> ANA[Analytics queries]
  ID --> DB[(PostgreSQL)]
  PROG --> DB
  ENR --> DB
  LIFE --> DB
  RULE --> DB
  ANA --> DB
  DB -. document metadata .-> DOC[Azure Blob adapter - future]
```

## Decisions

1. **Modular monolith:** one deployable NestJS API with bounded modules. This avoids distributed-system overhead during the hackathon while preserving extraction boundaries.
2. **Canonical identity:** one Beneficiary row. The platform generates `beneficiaryCode`; `externalId` preserves an existing Nirmaan identifier. Exact external ID, normalized phone and email are duplicate signals. No automatic merge.
3. **Many-to-many participation:** Enrollment connects Beneficiary and Program. Unique `(beneficiaryId, programId)` prevents accidental duplicate enrollment in the same intervention.
4. **Append-oriented history:** JourneyEvent records meaningful lifecycle changes and is designed to be append-only. Production should prevent edits/deletes except through governed correction events.
5. **Policy-driven eligibility:** Program-specific JSON rules are evaluated by backend code. The rule result stores matched/missing conditions and an explanation. The MVP uses a small allow-listed operator set, not arbitrary expressions or JavaScript evaluation.
6. **Human approval:** evaluation creates PENDING or INCOMPLETE results. Approval is a distinct action; enrollment is another distinct action. The evaluator never enrolls by itself.
7. **Hybrid AI boundary:** AI may later help explain rules, summarize history, or suggest a follow-up question. It must not invent eligibility policy, bypass mandatory criteria, or make the enrollment decision.
8. **Data storage:** PostgreSQL stores structured records and document metadata. Azure Blob Storage stores document bytes in private containers. Use managed identity and short-lived upload/download URLs in Azure.
9. **Security:** JWT is included for local demo access. Enterprise SSO, fine-grained program scoping, audit actor propagation, secrets management and production privacy controls remain mandatory before real beneficiary data is used.

## Eligibility evaluation flow

```mermaid
sequenceDiagram
  participant Officer
  participant UI as Next.js
  participant API as NestJS
  participant DB as PostgreSQL
  Officer->>UI: Evaluate beneficiary
  UI->>API: POST /eligibility/evaluate
  API->>DB: Load beneficiary, enrollments, target program rules
  API->>API: Evaluate allow-listed rule conditions
  API->>DB: Persist matched/missing conditions + status
  API-->>UI: Pending recommendations / incomplete assessments
  Officer->>UI: Approve or reject
  UI->>API: POST /eligibility/:id/decision
  API->>DB: Persist reviewer decision + journey event
  Officer->>UI: Enroll approved beneficiary
  UI->>API: POST /eligibility/:id/enroll
  API->>DB: Create enrollment + event + mark recommendation enrolled
```

## Scale path

- Add a transactional outbox and worker when eligibility evaluation and notifications should run asynchronously.
- Add program-level authorization filters and tenant/organization boundaries before expanding to multiple partner organizations.
- Add rule versioning and immutable evaluation snapshots to reproduce historical decisions.
- Add read models/materialized views for high-volume dashboards.
- Split modules into services only when independent scaling, ownership or release cadence justifies the operational cost.
