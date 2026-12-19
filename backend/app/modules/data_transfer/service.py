"""Import validation and report generation for the CRM."""

import re
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.exc import DBAPIError
from starlette.concurrency import run_in_threadpool

from app.modules.data_transfer.pdf_report import make_pdf
from app.modules.data_transfer.schemas import ImportIssue, ImportResult
from app.modules.data_transfer.spreadsheets import (
    MAX_REPORT_BYTES,
    MAX_REPORT_ROWS,
    make_report,
    parse_upload,
)
from app.modules.hcp.schemas import HCPCreate, normalize_hcp_phone

REPORT_HEADERS = {
    "interactions": (
        "Interaction ID",
        "HCP ID",
        "HCP name",
        "User ID",
        "User name",
        "Interaction date (UTC)",
        "Type",
        "Subject",
        "Notes",
        "Meeting summary",
        "Discussed products (ID and name)",
        "Sentiment",
        "Outcomes",
    ),
    "samples": (
        "Interaction ID",
        "HCP ID",
        "HCP name",
        "User ID",
        "User name",
        "Interaction date (UTC)",
        "Sample name",
        "Quantity",
    ),
    "followups": (
        "Follow-up ID",
        "Interaction ID",
        "HCP ID",
        "HCP name",
        "Assigned user ID",
        "Assigned user name",
        "Due date (UTC)",
        "Status",
        "Notes",
        "Created at (UTC)",
        "Updated at (UTC)",
    ),
}


def canonical_phone(phone):
    try:
        return normalize_hcp_phone(phone) if phone else None
    except ValueError:
        return None


class DataTransferService:
    def __init__(self, repository):
        self.repository = repository

    async def import_hcps(self, filename, content, preview, assigned_to):
        rows = await run_in_threadpool(parse_upload, filename, content)
        catalog = await self.repository.catalog()
        candidates, issues = [], []
        for row, values, error in rows:
            try:
                if error:
                    raise ValueError(error)
                names = [
                    name.strip()
                    for name in re.split(r"[;,|]", values.pop("specializations", ""))
                    if name.strip()
                ]
                missing = [name for name in names if name.casefold() not in catalog]
                if missing:
                    raise ValueError(
                        "Unknown specialization: "
                        + ", ".join(missing)[:250]
                        + ". Add it to the catalog first."
                    )
                fields = {key: value or None for key, value in values.items()}
                record = HCPCreate(
                    **fields,
                    specialization_ids=list(
                        dict.fromkeys(catalog[name.casefold()] for name in names)
                    ),
                )
                candidates.append((row, record))
            except ValidationError as exc:
                reason = "; ".join(
                    f"{'.'.join(map(str, item['loc']))}: {item['msg']}"
                    for item in exc.errors(include_input=False)
                )
                issues.append(ImportIssue(row=row, status="invalid", reason=reason))
            except ValueError as exc:
                issues.append(ImportIssue(row=row, status="invalid", reason=str(exc)))
        try:
            if not preview and candidates:
                await self.repository.lock_import()
            if assigned_to is not None and not await self.repository.active_rep(
                assigned_to
            ):
                raise HTTPException(
                    422, "Assign to an active field representative or leave unassigned."
                )
            existing = (
                await self.repository.duplicate_contacts(
                    {record.email.casefold() for _, record in candidates},
                    {record.phone for _, record in candidates if record.phone},
                )
                if candidates
                else []
            )
            emails = {email.strip().casefold() for email, _ in existing if email}
            phones = {canonical_phone(phone) for _, phone in existing if phone}
            unique = []
            for row, record in candidates:
                email, phone = record.email.casefold(), record.phone
                duplicate = email in emails or (phone is not None and phone in phones)
                if duplicate:
                    reason = (
                        "Email already exists"
                        if email in emails
                        else "Phone already exists"
                    )
                    issues.append(
                        ImportIssue(
                            row=row,
                            status="duplicate",
                            reason=reason + " in CRM or this file.",
                        )
                    )
                    continue
                emails.add(email)
                if phone:
                    phones.add(phone)
                unique.append(record)
            if not preview:
                await self.repository.insert_hcps(unique, assigned_to)
        except DBAPIError as exc:
            await self.repository.db.rollback()
            if getattr(exc.orig, "sqlstate", None) in {"55P03", "40P01"}:
                raise HTTPException(
                    409, "Another CRM update is in progress. Please retry the import."
                ) from None
            raise
        return ImportResult(
            preview=preview,
            total=len(rows),
            valid=len(unique),
            imported=0 if preview else len(unique),
            skipped=sum(issue.status == "duplicate" for issue in issues),
            invalid=sum(issue.status == "invalid" for issue in issues),
            issues=sorted(issues, key=lambda issue: issue.row),
        )

    async def export(self, report_type, file_format, from_date, to_date, owner_id=None):
        if (
            not date(2000, 1, 1) <= from_date <= to_date <= date(9999, 12, 30)
            or (to_date - from_date).days >= 366
        ):
            raise HTTPException(
                422, "Select a valid reporting period of up to 366 days."
            )
        start = datetime.combine(from_date, datetime.min.time(), tzinfo=timezone.utc)
        end = datetime.combine(
            to_date + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc
        )
        titles = {
            "interactions": "Interactions",
            "samples": "Sample distribution",
            "followups": "Follow-ups",
        }
        types = list(titles) if report_type == "combined" else [report_type]
        sections, row_count, byte_count = [], 0, 0
        max_rows = 2000 if file_format == "pdf" else MAX_REPORT_ROWS
        max_bytes = 5 * 1024 * 1024 if file_format == "pdf" else MAX_REPORT_BYTES
        for kind in types:
            stream = await self.repository.report(kind, start, end, owner_id=owner_id)
            rows = []
            try:
                async for record in stream:
                    for row in self.report_rows(kind, record):
                        row_count += 1
                        byte_count += sum(
                            len(str(value).encode("utf-8"))
                            for value in row
                            if value is not None
                        )
                        if row_count > max_rows or byte_count > max_bytes:
                            raise HTTPException(
                                422, "Report is too large. Choose a shorter date range."
                            )
                        rows.append(row)
            finally:
                await stream.close()
            sections.append((titles[kind], REPORT_HEADERS[kind], rows))
        if file_format == "pdf":
            return await run_in_threadpool(make_pdf, sections, from_date, to_date)
        return await run_in_threadpool(make_report, sections, file_format)

    @staticmethod
    def report_rows(report_type, record):
        if report_type == "samples":
            for sample in record.samples or []:
                if isinstance(sample, dict) and sample.get("name"):
                    yield (
                        *record[:6],
                        str(sample["name"]),
                        sample.get("quantity")
                        if isinstance(sample.get("quantity"), int)
                        else None,
                    )
        elif report_type == "interactions":
            products = "; ".join(
                f"{product.get('id', '')}: {product.get('name', '')}"
                for product in record.discussed_products or []
                if isinstance(product, dict)
            )
            yield (*record[:10], products, record.sentiment, record.outcomes)
        else:
            yield tuple(record)
