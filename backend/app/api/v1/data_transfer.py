from datetime import date

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.middleware.rate_limit import shared_limit
from app.core.config import settings
from app.core.dependencies import require_roles
from app.db.database import get_db
from app.modules.data_transfer.repository import DataTransferRepository
from app.modules.data_transfer.schemas import FileFormat, ImportResult, ReportType
from app.modules.data_transfer.service import DataTransferService
from app.modules.data_transfer.spreadsheets import MAX_UPLOAD

router = APIRouter()
require_transfer_manager = require_roles("admin", "sales_manager")


def get_service(db: AsyncSession = Depends(get_db)):
    return DataTransferService(DataTransferRepository(db))


@router.post("/hcps/import", response_model=ImportResult)
async def import_hcps(
    file: UploadFile = File(...),
    preview: bool = Query(True),
    assigned_to: int | None = Query(None, gt=0, le=2147483647),
    service: DataTransferService = Depends(get_service),
    user=Depends(require_transfer_manager),
):
    try:
        if settings.APP_ENV == "production":
            await shared_limit(None, "hcp_import", 10, principal=str(user.id))
        content = await file.read(MAX_UPLOAD + 1)
        if len(content) > MAX_UPLOAD:
            raise HTTPException(413, "Upload a file of up to 5 MB.")
        return await service.import_hcps(
            file.filename or "", content, preview, assigned_to
        )
    finally:
        await file.close()


@router.get("/reports/export")
async def export_report(
    report: ReportType,
    format: FileFormat,
    from_date: date,
    to_date: date,
    service: DataTransferService = Depends(get_service),
    user=Depends(require_transfer_manager),
):
    if settings.APP_ENV == "production":
        await shared_limit(None, "report_export", 12, principal=str(user.id))
    data = await service.export(report, format, from_date, to_date)
    content_type = {
        "csv": "text/csv; charset=utf-8",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "pdf": "application/pdf",
    }[format]
    filename = f"{report}_{from_date}_{to_date}.{format}"
    return Response(
        data,
        media_type=content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
