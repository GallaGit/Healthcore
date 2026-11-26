"""Incident HTTP endpoints: CSV analysis plus centralized manager CRUD."""

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse

from services.app.core.access import AccessModule
from services.app.core.deps import require_human_module_access, require_module_access
from services.app.core.service_identity import ServicePrincipal
from services.app.domain.incident_manager_service import (
    IncidentNotFoundError,
    IncidentValidationError,
    create_incident,
    get_incident,
    get_incident_summary,
    list_incidents,
    update_incident_status,
)
from services.app.domain.incident_service import analyze_csv_bytes, results_csv_path
from services.app.models.incident import (
    Incident,
    IncidentAnalysisSummary,
    IncidentCreate,
    IncidentListItem,
    IncidentStatusUpdate,
    IncidentSummary,
)
from services.app.models.user import UserPublic, UserRole
from services.incidents_analysis.csv_reader import IncidentCsvError

router = APIRouter(prefix="/api/incidents", tags=["incidents"])

MAX_INCIDENT_CSV_BYTES = 5 * 1024 * 1024
_CSV_READ_CHUNK_SIZE = 64 * 1024

_incidents_summary = require_human_module_access(
    AccessModule.INCIDENTS,
    min_role=UserRole.EMPLOYEE,
)
_incidents_ops = require_human_module_access(
    AccessModule.INCIDENTS,
    min_role=UserRole.SUPERVISOR,
)
_incidents_read = require_module_access(
    AccessModule.INCIDENTS,
    min_role=UserRole.SUPERVISOR,
    service_scope="incidents:read",
)
_incidents_write = require_module_access(
    AccessModule.INCIDENTS,
    min_role=UserRole.SUPERVISOR,
    service_scope="incidents:write",
)


def _validation_http_exception(exc: IncidentValidationError) -> HTTPException:
    return HTTPException(
        status_code=400,
        detail=[error.as_dict() for error in exc.errors],
    )


async def read_upload_with_limit(
    file: UploadFile,
    max_bytes: int = MAX_INCIDENT_CSV_BYTES,
) -> bytes:
    """Read an upload in chunks and reject it once it exceeds ``max_bytes``."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(_CSV_READ_CHUNK_SIZE)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=413,
                detail="The CSV file exceeds the 5 MB size limit.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/analyze", response_model=IncidentAnalysisSummary)
async def analyze(
    file: UploadFile = File(...),
    _current_user: UserPublic = Depends(_incidents_ops),
):
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="CSV file required")

    content = await read_upload_with_limit(file)
    try:
        return analyze_csv_bytes(content)
    except IncidentCsvError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/results/export")
async def export_last_results(
    _current_user: UserPublic = Depends(_incidents_ops),
):
    results_csv = results_csv_path()
    if not results_csv.exists():
        raise HTTPException(
            status_code=404,
            detail="No analysis results available. Run POST /api/incidents/analyze first.",
        )
    return FileResponse(
        path=results_csv,
        media_type="text/csv",
        filename="results.csv",
    )


@router.get("/summary", response_model=IncidentSummary)
def incidents_summary(
    _current_user: UserPublic = Depends(_incidents_summary),
):
    """Return aggregated metrics; zeros when the store is empty."""
    return get_incident_summary()


@router.post("", response_model=Incident, status_code=201)
def create_incident_endpoint(
    payload: IncidentCreate,
    _writer: UserPublic | ServicePrincipal = Depends(_incidents_write),
):
    """Register a new incident with field-level validation.

    Humans need Supervisor+ in Clinical Operations; service principals need
    ``incidents:write``. Unauthorized callers get an explicit 403.
    """
    try:
        return create_incident(payload)
    except IncidentValidationError as exc:
        raise _validation_http_exception(exc) from exc


@router.get("", response_model=list[IncidentListItem])
def list_incidents_endpoint(
    status: str | None = Query(default=None),
    origin: str | None = Query(default=None),
    branch: str | None = Query(default=None),
    category: str | None = Query(default=None),
    _reader: UserPublic | ServicePrincipal = Depends(_incidents_read),
):
    """List incidents with optional filters (lean list projection)."""
    return list_incidents(
        status=status,
        origin=origin,
        branch=branch,
        category=category,
    )


@router.get("/{incident_id}", response_model=Incident)
def get_incident_endpoint(
    incident_id: int,
    _reader: UserPublic | ServicePrincipal = Depends(_incidents_read),
):
    """Return one incident or 404."""
    try:
        return get_incident(incident_id)
    except IncidentNotFoundError:
        raise HTTPException(status_code=404, detail="Incident not found")


@router.patch("/{incident_id}/status", response_model=Incident)
def patch_incident_status_endpoint(
    incident_id: int,
    payload: IncidentStatusUpdate,
    _writer: UserPublic | ServicePrincipal = Depends(_incidents_write),
):
    """Update incident status when the lifecycle transition is allowed.

    Same scope contract as ``POST /api/incidents`` (``incidents:write``).
    """
    try:
        return update_incident_status(incident_id, payload)
    except IncidentNotFoundError:
        raise HTTPException(status_code=404, detail="Incident not found")
    except IncidentValidationError as exc:
        raise _validation_http_exception(exc) from exc
