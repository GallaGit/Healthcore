# RBAC design: Role × Department

HealthCore authorization uses **two independent axes**. They must not be
collapsed into a single permissions table.

| Axis | Field | Answers | Values |
|------|-------|---------|--------|
| Capability | `role` | What can this person **do**? | `employee` < `supervisor` < `admin` |
| Data scope | `department` | Which **information** concerns them? | CONTEXT departments below |

## Evaluation order

Every protected request:

1. Authenticate (Bearer JWT)
2. Does the **role** allow the action? → else **403** `Not enough permissions`
3. Does the **department** allow this module’s data? → else **403** `Not authorized for this department data`
4. Handler

UI may hide links for UX. The API is the security boundary — unauthorized
callers receive an explicit rejection, never `200` with an empty list.

## Departments (v1)

- `clinical_operations` — owns **Incidents**; shares **Inventory**
- `patient_access`
- `revenue_finance` — Sales staff map here; owns Suppliers/RFP; shares **Inventory**
- `compliance`
- `people` (HHRR)
- `technology`
- `executive` — shares Reporting with clinical operations

## Capability matrix (summary)

| Capability | Employee | Supervisor | Admin |
|------------|----------|------------|-------|
| Dashboard / summary | yes | yes | yes |
| Module detail APIs | no | yes (in-scope) | yes |
| Telemetry report | no | no | yes |
| Agent / Knowledge | yes | yes | yes |
| Assign role / department | no | no | yes |
| Cross-department data | no | no | yes |

## Implementation map

- Models: `services/app/models/user.py` (`UserRole`, `Department`, legacy role map)
- Primitives: `services/app/core/access.py` (`MODULE_DEPARTMENTS`, rank helpers, CONTEXT labels)
- Deps: `services/app/core/deps.py` (`require_capability`, `require_department_scope`, `require_human_module_access`, `require_module_access`)
- Admin API: `services/app/routers/admin_access.py` (`/admin/access/*`, Admin-only)
- Admin UI: `uis/backoffice/app/admin/access` — Roles & departments console
- Migration: `scripts/migrate_rbac_roles.py`
- Tests: `tests/test_rbac_access.py`, `tests/test_admin_access.py`

## Migration of existing users

```bash
PYTHONPATH=. uv run python scripts/migrate_rbac_roles.py --dry-run
PYTHONPATH=. uv run python scripts/migrate_rbac_roles.py --department clinical_operations
```

Legacy: `user`→`employee`, `manager`→`supervisor`. Non-admins must receive an
explicit department. Admins may keep `department` null (cross-cutting).

## Out of scope

- Casbin/OPA policy engines
- A dedicated `sales` department id (Sales → `revenue_finance`)
- Reading `company-choise.md`
