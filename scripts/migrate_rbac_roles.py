"""One-shot TinyDB migration: legacy roles → employee/supervisor/admin + department.

Usage (from repo root)::

    PYTHONPATH=. uv run python scripts/migrate_rbac_roles.py --department clinical_operations
    PYTHONPATH=. uv run python scripts/migrate_rbac_roles.py --department revenue_finance --dry-run

Maps ``user``→``employee``, ``manager``→``supervisor``. Leaves ``admin`` as
``admin``. Non-admin users without a department receive ``--department``.
Admins keep cross-cutting scope and may keep ``department`` null.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.app.core.database import users_table  # noqa: E402
from services.app.models.user import Department, LEGACY_ROLE_MAP  # noqa: E402


def migrate(*, department: str | None, dry_run: bool) -> int:
    dept_value: str | None = None
    if department:
        dept_value = Department(department).value

    changed = 0
    for doc in users_table.all():
        raw_role = str(doc.get("role") or "").strip().lower()
        mapped = LEGACY_ROLE_MAP.get(raw_role)
        if mapped is None:
            print(f"doc_id={doc.doc_id}: unknown role {raw_role!r} — skip")
            continue
        new_role = mapped.value

        updates: dict = {}
        if doc.get("role") != new_role:
            updates["role"] = new_role

        current_dept = doc.get("department")
        if new_role != "admin" and not current_dept:
            if not dept_value:
                print(
                    f"doc_id={doc.doc_id}: non-admin needs --department "
                    f"(email={doc.get('email')})"
                )
                return 2
            updates["department"] = dept_value

        if not updates:
            continue

        changed += 1
        print(f"doc_id={doc.doc_id} email={doc.get('email')} → {updates}")
        if not dry_run:
            users_table.update(updates, doc_ids=[doc.doc_id])

    print(f"{'Would update' if dry_run else 'Updated'} {changed} user(s).")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--department",
        choices=[d.value for d in Department],
        default=None,
        help="Department assigned to non-admin users missing one",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print changes without writing TinyDB",
    )
    args = parser.parse_args()
    return migrate(department=args.department, dry_run=args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
