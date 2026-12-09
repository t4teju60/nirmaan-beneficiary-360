# Nirmaan Beneficiary 360 — Functional Flow

## Lifecycle at a glance

```mermaid
flowchart TD
    A[User signs in] --> B{Role and project access}
    B --> C[Create or select project]
    C --> D[Configure interventions and order]
    D --> E[Assign project users]
    E --> F[Search central beneficiary registry]
    F --> G{Person already exists?}
    G -- Yes --> H[Add existing beneficiary to project roster]
    G -- No --> I[Capture beneficiary profile and consent]
    I --> J{Possible duplicate by external ID, phone or email?}
    J -- Yes --> K[Stop creation and send matches for manual review]
    K --> F
    J -- No --> L[Create central Beneficiary and generated Nirmaan code]
    L --> M[Create ProjectBeneficiary membership]
    H --> N[Open Beneficiary 360]
    M --> N
    N --> O[Enroll in first applicable intervention]
    O --> P[Update progress, notes and program data]
    P --> Q{Intervention completed?}
    Q -- No --> P
    Q -- Yes --> R[Append journey event and continue to next stage]
    R --> S[Run eligibility rules for next intervention]
    S --> T{All configured conditions met?}
    T -- No --> U[INCOMPLETE: show missing criteria for follow-up]
    U --> P
    T -- Yes --> V[PENDING: recommendation awaiting human review]
    V --> W{Human decision}
    W -- Reject --> X[Record rejection and reason]
    W -- Approve --> Y[Approved recommendation]
    Y --> Z[User explicitly selects Enroll]
    Z --> AA[Create project-scoped Impact Hiring enrolment]
    AA --> AB[Update hiring progress and outcome fields]
    AB --> AC[Append journey events]
    AC --> AD[Impact Insights aggregates project data]
    X --> AD
    P --> AD
```

## Key workflow rules

1. **One person, one central identity.** A project adds a membership link; it does not clone the beneficiary record.
2. **Project isolation.** Project users operate on projects assigned to them. Enrolments and eligibility results carry project context.
3. **Duplicate handling is review-based.** External ID, normalized phone and normalized email matches block a new registration; the system does not automatically merge records.
4. **Intervention order matters.** A later intervention is blocked until the previous configured intervention in that project is completed.
5. **Eligibility is explainable.** The rule engine records matched and missing conditions. `INCOMPLETE` means follow-up is needed, not that the beneficiary is rejected.
6. **Human approval is mandatory.** A `PENDING` recommendation must be approved before the dedicated Impact Hiring enrolment action can create an enrolment. Approval alone does not enrol.
7. **Journey is cumulative.** Registration, project membership, enrolment, status changes and progress updates create timeline events.
8. **Insights are derived.** Dashboard metrics are calculated from beneficiary memberships, enrolments and captured outcome fields. Hiring status indicators are not verified placement evidence.

## Role lanes

- **Central Admin:** global project and beneficiary oversight; can view all projects.
- **Program Manager:** creates/manages projects, configures interventions and eligibility rules, assigns project users, and manages beneficiaries/enrolments in assigned projects.
- **Field Officer:** works with beneficiaries, project rosters, eligibility evaluation/review and intervention progress in assigned projects.

The current role implementation is suitable for a hackathon demonstration. Before a real pilot, validate every endpoint against the final approved authorization matrix.
