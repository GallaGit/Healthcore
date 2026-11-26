"""Role × department authorization primitives (two independent axes).

Role answers capability ("what can this person do?").
Department answers data scope ("which information concerns them?").
Do not collapse these into a single permissions table.
"""

from __future__ import annotations

from enum import Enum

from services.app.models.user import Department, UserPublic, UserRole

# Capability hierarchy — higher includes lower.
ROLE_RANK: dict[UserRole, int] = {
    UserRole.EMPLOYEE: 1,
    UserRole.SUPERVISOR: 2,
    UserRole.ADMIN: 3,
}


class AccessModule(str, Enum):
    """Logical modules used for department data-scope checks."""

    INCIDENTS = "incidents"
    INVENTORY = "inventory"
    SUPPLIERS = "suppliers"
    REPORTING = "reporting"
    TELEMETRY = "telemetry"
    PEOPLE = "people"
    COMPLIANCE = "compliance"
    RFP = "rfp"
    AGENT = "agent"


# Module → departments that may see that module's data.
# Admin bypasses this map (cross-cutting). Empty frozenset = role gate only.
MODULE_DEPARTMENTS: dict[AccessModule, frozenset[Department]] = {
    AccessModule.INCIDENTS: frozenset({Department.CLINICAL_OPERATIONS}),
    AccessModule.INVENTORY: frozenset(
        {Department.CLINICAL_OPERATIONS, Department.REVENUE_FINANCE}
    ),
    AccessModule.SUPPLIERS: frozenset({Department.REVENUE_FINANCE}),
    AccessModule.REPORTING: frozenset(
        {Department.CLINICAL_OPERATIONS, Department.EXECUTIVE}
    ),
    AccessModule.TELEMETRY: frozenset(),  # Admin capability only
    AccessModule.PEOPLE: frozenset({Department.PEOPLE}),
    AccessModule.COMPLIANCE: frozenset({Department.COMPLIANCE}),
    AccessModule.RFP: frozenset({Department.REVENUE_FINANCE}),
    AccessModule.AGENT: frozenset(),  # all authenticated roles; no dept filter
}

# Official labels from HealthCore CONTEXT.md / company briefing (ES).
ROLE_LABELS: dict[UserRole, str] = {
    UserRole.EMPLOYEE: "Empleado",
    UserRole.SUPERVISOR: "Supervisor",
    UserRole.ADMIN: "Admin",
}

ROLE_CAPABILITIES: dict[UserRole, list[str]] = {
    UserRole.EMPLOYEE: [
        "View dashboard and department summary cards",
        "Use the Knowledge / agent assistant",
    ],
    UserRole.SUPERVISOR: [
        "All Employee capabilities",
        "Open in-scope module detail pages and APIs",
        "Create and update operational records in-scope",
        "Approve / escalate within authority",
    ],
    UserRole.ADMIN: [
        "All Supervisor capabilities",
        "Cross-department data visibility",
        "Telemetry technical report",
        "Assign role and department to users",
    ],
}

# Official department names from CONTEXT.md § Cómo está organizada la empresa.
DEPARTMENT_LABELS: dict[Department, str] = {
    Department.CLINICAL_OPERATIONS: "Operaciones Clínicas",
    Department.PATIENT_ACCESS: "Experiencia del Paciente y Acceso",
    Department.REVENUE_FINANCE: "Ciclo de Ingresos y Facturación",
    Department.COMPLIANCE: "Cumplimiento y Gobierno del Dato",
    Department.PEOPLE: "Personas y Fuerza Laboral",
    Department.TECHNOLOGY: "Tecnología",
    Department.EXECUTIVE: "Dirección Ejecutiva",
}

DEPARTMENT_OWNED_MODULES: dict[Department, list[AccessModule]] = {
    Department.CLINICAL_OPERATIONS: [
        AccessModule.INCIDENTS,
        AccessModule.INVENTORY,
        AccessModule.REPORTING,
    ],
    Department.PATIENT_ACCESS: [],
    Department.REVENUE_FINANCE: [
        AccessModule.INVENTORY,
        AccessModule.SUPPLIERS,
        AccessModule.RFP,
    ],
    Department.COMPLIANCE: [AccessModule.COMPLIANCE],
    Department.PEOPLE: [AccessModule.PEOPLE],
    Department.TECHNOLOGY: [],
    Department.EXECUTIVE: [AccessModule.REPORTING],
}


def role_catalog() -> list[dict[str, object]]:
    return [
        {
            "id": role.value,
            "label": ROLE_LABELS[role],
            "rank": ROLE_RANK[role],
            "capabilities": ROLE_CAPABILITIES[role],
        }
        for role in (
            UserRole.EMPLOYEE,
            UserRole.SUPERVISOR,
            UserRole.ADMIN,
        )
    ]


def department_catalog() -> list[dict[str, object]]:
    return [
        {
            "id": dept.value,
            "label": DEPARTMENT_LABELS[dept],
            "modules": [m.value for m in DEPARTMENT_OWNED_MODULES.get(dept, [])],
        }
        for dept in Department
    ]


def role_at_least(user: UserPublic, minimum: UserRole) -> bool:
    return ROLE_RANK.get(user.role, 0) >= ROLE_RANK[minimum]


def department_allows(user: UserPublic, module: AccessModule) -> bool:
    """True when the user's department may see ``module`` data.

    Admins always pass. Modules with an empty owner set skip department
    filtering (capability-only gates such as telemetry/agent).
    """
    if user.role == UserRole.ADMIN:
        return True
    owners = MODULE_DEPARTMENTS.get(module, frozenset())
    if not owners:
        return True
    if user.department is None:
        return False
    return user.department in owners
