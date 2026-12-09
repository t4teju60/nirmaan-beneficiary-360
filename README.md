# Nirmaan Beneficiary 360 — Hackathon MVP

Beneficiary 360 is a project-aware beneficiary lifecycle application for Nirmaan. It maintains one central identity for each person while allowing each project to manage its own roster, interventions, enrolments, progress updates and outcomes. Central administrators can view the consolidated beneficiary journey across projects; project users work within the projects assigned to them.

> **MVP scope:** School Adoption, Skill Development and Impact Hiring are represented as configurable interventions/programs. Eligibility is rule-based. An eligibility result is a recommendation—not an automatic enrolment. A human decision is required before Impact Hiring enrolment.

## 1. What the MVP supports

- Secure demo login using JWT and three application roles.
- Central beneficiary registry with generated Nirmaan beneficiary code and optional existing/external ID.
- Duplicate checks against existing external ID, normalized phone number and normalized email. Potential matches are returned for review; the system does not automatically merge records.
- Project creation and configuration, including the interventions available to that project.
- Project roster: add an existing beneficiary to a project without creating a second person record.
- Project-level user assignment and project-scoped data retrieval.
- Program/intervention configuration: create, edit, activate/deactivate, reorder and archive.
- Configurable eligibility rules using beneficiary profile attributes and completed prior interventions.
- Eligibility evaluation with matched and missing conditions, pending human approval, rejection with reason, and explicit enrolment after approval.
- Intervention enrolment progress updates (`ENROLLED`, `IN_PROGRESS`, `COMPLETED`, `WITHDRAWN`) and program-specific data capture.
- Consolidated beneficiary profile with project memberships, enrolments, recommendations and chronological journey events.
- Impact Insights dashboard with project filter, headline metrics, intervention/project comparisons, geographic reach, education distribution and hiring outcome signals derived from captured program data.

## 2. Application modules

### Frontend modules

| Module / route | Purpose | Main user actions |
|---|---|---|
| Login (`/login`) | Authenticate demo users | Sign in and establish the JWT-backed session used by API requests |
| Overview (`/`) | Landing dashboard | Review top-level beneficiary, intervention, enrolment, completion and pending recommendation metrics |
| Projects (`/projects`) | Project administration and project workspace | Create/edit/archive projects, select linked interventions, assign project users, inspect project beneficiary roster |
| Beneficiaries (`/beneficiaries`) | Beneficiary registry and project roster view | Search records, register a person, select project context, identify possible duplicates |
| Beneficiary 360 (`/beneficiaries/:id`) | Person-level lifecycle view | Review profile, project memberships, intervention enrolments, eligibility recommendations, update progress and view journey timeline |
| Programs (`/programs`) | Intervention catalogue | Create/edit interventions, change display order, activate/deactivate/archive interventions and manage eligibility rules |
| Eligibility (`/eligibility`) | Eligibility work queue and rule management | Evaluate a beneficiary, inspect matched/missing criteria, approve/reject recommendations and enrol after approval |
| Impact Insights (`/insights`) | Leadership impact dashboard | Filter by project and review aggregate reach, intervention progress, geography, education and recorded hiring outcomes |

### Backend modules

| Backend module | Responsibility |
|---|---|
| `common/auth` | Login endpoint, JWT validation guard, role metadata and role guard |
| `beneficiaries` | Central beneficiary create/list/detail, duplicate checks, project-scoped visibility and project membership on registration |
| `projects` | Project CRUD/archive, project-program links, project-user assignment, project roster management and project access checks |
| `programs` | Intervention catalogue CRUD, ordering, activation/deactivation and safe archive behaviour |
| `eligibility` | Eligibility rule CRUD, condition validation, evaluation, recommendation queue, human decision and approved recommendation enrolment |
| `enrollments` | Project-scoped enrolment creation, stage-order validation, status/progress updates and journey-event creation |
| `analytics` | Authenticated dashboard aggregates, scoped to the projects assigned to the user where applicable |
| `PrismaService` | Prisma ORM access to PostgreSQL |

## 3. Architecture and technology

```text
Browser
  └── Next.js 14 + React + TypeScript
        └── REST calls with JWT Bearer token
              └── NestJS + TypeScript API (/api/v1)
                    ├── Authentication / role guards
                    ├── Beneficiaries
                    ├── Projects
                    ├── Programs
                    ├── Eligibility
                    ├── Enrollments / Journey events
                    └── Analytics
                          └── Prisma ORM
                                └── PostgreSQL 16
```

- **Frontend:** Next.js 14, React 18, TypeScript.
- **Backend:** NestJS 10, TypeScript, REST API.
- **Database:** PostgreSQL 16.
- **ORM:** Prisma 6.
- **Local runtime:** Docker Compose.
- **Authentication:** local JWT login with bcrypt password verification.
- **Charts:** client-side visualizations in the Impact Insights screen.
- **Document storage:** the `Document` model stores metadata/storage references. Azure Blob integration and actual production file storage are not implemented in this hackathon MVP.

The application is structured as a modular monolith: modules are separated by domain but deployed as one API service and one frontend service for the MVP.

## 4. Core data model and relationships

| Entity | What it represents |
|---|---|
| `User` | Application user and role (`CENTRAL_ADMIN`, `PROGRAM_MANAGER`, `FIELD_OFFICER`) |
| `Project` | A time-bound or operational Nirmaan project/workstream with its own intervention set and roster |
| `ProjectProgram` | Join between a project and the interventions enabled for it; includes display order |
| `ProjectUser` | Join between a project and its assigned users |
| `Beneficiary` | Canonical person identity shared across projects; has generated `beneficiaryCode` and optional `externalId` |
| `ProjectBeneficiary` | Project-specific membership/roster entry for a beneficiary |
| `Program` | Configurable intervention, such as School Adoption, Skill Development or Impact Hiring |
| `Enrollment` | A beneficiary's participation in one program within one project; stores status, dates, notes and program-specific JSON data |
| `EligibilityRule` | Configurable conditions associated with a program |
| `EligibilityResult` | Evaluation result/recommendation for a beneficiary, program and optionally a project |
| `JourneyEvent` | Chronological activity/milestone event used by Beneficiary 360 |
| `Document` | Document metadata and storage key/reference; not a file blob store |
| `AuditLog` | Audit-related model reserved for recording application activity; comprehensive audit coverage is a production hardening item |

**Important identity rule:** do not create one beneficiary row per project. A person has one central `Beneficiary` record and can have multiple `ProjectBeneficiary` memberships. Project-specific enrolments and outcomes are stored against the project. The Beneficiary 360 profile consolidates the journey while respecting project visibility in the API.

## 5. Functional flow — end to end

### A. Project setup

1. Central Admin or an authorized Program Manager signs in.
2. Create a project with a unique project code and name.
3. Select the interventions that are available in that project and set their order.
4. Assign Program Managers and Field Officers to the project.
5. Project users see only projects assigned to them; Central Admin can view all projects.

### B. Beneficiary registration and project membership

1. User selects the active project context.
2. Search the beneficiary registry before creating a new record.
3. If the person already exists, add that beneficiary to the project roster. This creates a `ProjectBeneficiary` membership, not a duplicate beneficiary.
4. If the person is new, capture profile details, existing ID (if any), contact details, education/location and consent fields.
5. The API checks external ID, normalized phone and normalized email for possible duplicates.
6. If a possible duplicate is found, creation is blocked and the matching record(s) are returned to Central Admin for manual review.
7. If no duplicate is found, the API creates a central beneficiary code and person record, creates the project membership and records a journey event.

### C. Intervention lifecycle

1. The project defines which interventions are available and their sequence (for example School Adoption → Skill Development → Impact Hiring).
2. Enrol the beneficiary in the first applicable intervention. The API checks that the intervention belongs to the selected project and that the prior configured intervention is completed where a prior stage exists.
3. Update the enrolment as work progresses: `ENROLLED` → `IN_PROGRESS` → `COMPLETED`, or `WITHDRAWN` when applicable.
4. Capture program-specific details in `programData` and add notes/milestones.
5. Each enrolment creation, status change or progress-data update appends a `JourneyEvent` for the Beneficiary 360 timeline.

### D. Eligibility and Impact Hiring approval

1. Program Manager configures an active eligibility rule for the target intervention.
2. A project user runs eligibility evaluation for a beneficiary in a selected project.
3. The rule engine evaluates configured conditions such as age, completed prior program, education, location, gender, consent, guardian consent and identity status.
4. The result is `PENDING` when all conditions match, or `INCOMPLETE` when one or more conditions are missing/unmet. `INCOMPLETE` is a follow-up state, not an automatic rejection.
5. The user reviews matched and missing conditions in the Eligibility queue.
6. An authorized project user or Central Admin approves or rejects the recommendation and can record a reason.
7. Approval does not create an enrolment. The user must explicitly choose **Enroll**.
8. Impact Hiring enrolment is guarded by the API: it must originate from an approved eligibility recommendation. The resulting enrolment and decision are visible in the beneficiary journey.

### E. Impact Insights

1. The user opens Impact Insights.
2. The page loads the authenticated dashboard and available projects.
3. When a project is selected, the page loads that project's beneficiary roster and project-specific enrolments.
4. The page derives aggregate metrics and visualizations from returned beneficiary/enrolment data: reach, intervention performance, geographic reach, education profile and hiring outcome signals.
5. Hiring outcome counts are inferred from captured employment-status values containing terms such as `joined`, `employed` or `placed`. They are **recorded outcome signals**, not independently verified job placements.

## 6. Roles and access model

| Capability | Central Admin | Program Manager | Field Officer |
|---|---:|---:|---:|
| View all projects | Yes | Assigned projects | Assigned projects |
| Create project | Yes | Yes | No |
| Edit/archive project | Yes | Assigned project | No |
| Assign project users | Yes | Assigned project | No |
| Register/add beneficiary to project | Yes | Assigned project | Assigned project |
| Manage interventions and eligibility rules | Yes | Yes | No |
| Evaluate eligibility | Yes | Assigned project | Assigned project |
| Review eligibility recommendation | Yes | Assigned project | Assigned project (project membership is the current API authorization boundary) |
| Create/update enrolment and progress | Yes | Assigned project | Assigned project |
| View Impact Insights | All-project scope | Assigned-project scope | Assigned-project scope |

**Authorization caveat:** this is a hackathon-grade access model. Before real deployment, enforce the intended permission matrix consistently on every endpoint and action, and perform a security review. The current code's exact guard coverage is not equivalent to a production policy engine.

## 7. Local setup with Docker Compose

### Prerequisites

- Docker Desktop installed and running.
- Docker Compose v2 available (`docker compose version`).

### Start the application

From the repository root (the directory containing `docker-compose.yml`):

```powershell
docker compose up --build -d
```

Check service status and logs:

```powershell
docker compose ps
docker compose logs -f backend
docker compose logs -f frontend
```

Open:

- Frontend: <http://localhost:3000>
- API base: <http://localhost:4000/api/v1>

The backend startup command in this MVP runs Prisma `db push`, seeds demo data and starts the API. For an existing database, review the Prisma warning/output and take a backup before schema changes. Do **not** use `--accept-data-loss` as a routine fix and do not run `docker compose down -v` unless you intentionally want to delete the local PostgreSQL volume and all its data.

### Seeded demo accounts

| Role | Email | Password |
|---|---|---|
| Central Admin | `admin@nirmaan.local` | `ChangeMe123!` |
| Program Manager | `manager@nirmaan.local` | `ChangeMe123!` |
| Field Officer | `field@nirmaan.local` | `ChangeMe123!` |

These credentials are for local demonstration only. Change/remove them before any shared or deployed environment.

## 8. API reference (MVP routes)

All routes are under `/api/v1`. Except the login route, API calls are expected to include `Authorization: Bearer <accessToken>`.

| Method | Route | Purpose |
|---|---|---|
| `POST` | `/auth/login` | Authenticate and return access token |
| `GET` | `/projects` | List projects visible to current user |
| `POST` | `/projects` | Create project |
| `PATCH` | `/projects/:id` | Update project and configured intervention list |
| `DELETE` | `/projects/:id` | Delete an unused project or archive a project with activity |
| `GET` | `/projects/users` | List users for project assignment |
| `POST` | `/projects/:id/users` | Assign a user to a project |
| `DELETE` | `/projects/:id/users/:userId` | Remove project assignment |
| `GET` | `/projects/:id/beneficiaries` | List project roster and project enrolments |
| `POST` | `/projects/:id/beneficiaries` | Add an existing beneficiary to a project |
| `GET` | `/beneficiaries` | Search/list beneficiaries, optionally scoped by project |
| `GET` | `/beneficiaries/:id` | Get Beneficiary 360 profile and journey |
| `POST` | `/beneficiaries` | Register beneficiary and optionally add to a project |
| `GET` | `/programs` | List interventions |
| `POST` | `/programs` | Create intervention |
| `PATCH` | `/programs/:id` | Update intervention, order or active state |
| `DELETE` | `/programs/:id` | Delete unused intervention or archive one referenced by history |
| `GET` | `/eligibility/rules` | List eligibility rules |
| `POST` | `/eligibility/rules` | Create eligibility rule |
| `PATCH` | `/eligibility/rules/:id` | Update eligibility rule |
| `DELETE` | `/eligibility/rules/:id` | Deactivate/archive eligibility rule |
| `POST` | `/eligibility/evaluate` | Evaluate beneficiary against configured rules in a project |
| `GET` | `/eligibility/recommendations` | List recommendations visible to current user |
| `POST` | `/eligibility/:id/decision` | Approve or reject recommendation |
| `POST` | `/eligibility/:id/enroll` | Create enrolment from approved recommendation |
| `GET` | `/enrollments` | List enrolments visible to current user |
| `POST` | `/enrollments` | Create a non-Impact-Hiring enrolment |
| `PATCH` | `/enrollments/:id` | Update status, notes and program data |
| `PATCH` | `/enrollments/:id/status` | Update enrolment status |
| `GET` | `/analytics/dashboard` | Return dashboard aggregate metrics |

## 9. Eligibility rule model

Rules are stored as JSON with an `all` array. All listed conditions must match for a recommendation to become `PENDING`.

```json
{
  "all": [
    { "field": "completedProgram", "op": "eq", "value": "SCHOOL_ADOPTION" },
    { "field": "age", "op": "gte", "value": 16 },
    { "field": "age", "op": "lte", "value": 25 },
    { "field": "educationLevel", "op": "in", "value": ["10th Pass", "12th Pass", "Graduate"] }
  ]
}
```

Supported fields in the evaluator: `age`, `completedProgram`, `educationLevel`, `location`, `gender`, `consentRecorded`, `guardianConsent`, `identityStatus`.

Supported operators: `eq`, `gte`, `lte`, `in`, `contains`.

## 10. Demo scenario

1. Sign in as `admin@nirmaan.local`.
2. Open Projects and select the seeded project (or create a project and link the interventions).
3. Assign the Program Manager and Field Officer to the project.
4. Open Beneficiaries and inspect the synthetic beneficiary `NIR-DEMO-1001` (Ananya Rao) if present in the seed data.
5. Open Beneficiary 360 and inspect project membership and prior intervention history.
6. Run eligibility evaluation for Impact Hiring in the relevant project.
7. Open Eligibility, inspect matched/missing criteria, approve the pending recommendation and then explicitly enrol.
8. Update the Impact Hiring enrolment with employment status/outcome data and save.
9. Open Impact Insights, select the project and review the derived metrics and charts.

The seeded data is synthetic and intended for local demonstration only. The eligibility result depends on the current date, configured rules and the beneficiary's seeded profile/history.

## 11. Current limitations and production-readiness backlog

- Replace demo JWT login with organization SSO (for example Microsoft Entra ID), secure cookie/session handling, refresh/revocation and managed secrets.
- Revisit authorization end-to-end. Ensure every beneficiary, project, rule, recommendation, enrolment and analytics operation applies a consistent project/role policy.
- Replace the local timestamp-derived beneficiary code with a collision-safe sequence/ULID strategy and add database-level normalized identity constraints/transaction-safe duplicate handling.
- Replace `prisma db push` bootstrap with reviewed, versioned migrations and CI migration validation. Back up existing data before schema changes.
- Add concurrency-safe enrolment/eligibility operations and explicit transaction boundaries for recommendation decision plus enrolment.
- Add comprehensive unit, integration and end-to-end tests; the current repository is a hackathon MVP, not a certified production system.
- Add pagination, server-side filtering, export controls, accessibility checks and responsive/mobile field workflows.
- Implement private Azure Blob document storage, malware scanning, file validation, short-lived access URLs and retention policies. Current `Document` data is metadata only.
- Add comprehensive audit event writing, structured logs, request IDs, rate limits, security headers, monitoring and alerting.
- Add eligibility rule versioning, effective dates, reproducible evaluation snapshots and rule test cases.
- Add notification workflows and background processing for reminders, re-evaluation and integrations.
- Establish consent, guardian-consent, data minimization, retention/deletion, encryption and safeguarding controls before handling real beneficiary data, especially minors.
- Verify hiring outcomes with an explicit source/evidence workflow. The dashboard's current hiring metric is derived from entered status strings and is not independently verified.
- Review applicable legal, privacy and organizational safeguarding requirements before a live pilot.

## 12. Documentation and diagrams

- `docs/functional-flow.md` — readable end-to-end functional flow.
- `diagrams/nirmaan-beneficiary-360-final-functional-flow.drawio` — editable diagrams.net (draw.io) functional flow.
- `docs-architecture.md` — initial architecture notes; this README describes the current project-aware MVP scope.
