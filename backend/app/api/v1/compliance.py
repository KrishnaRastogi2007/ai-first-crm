"""Read and record internal compliance decisions."""
import base64
import binascii
import json
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError
from starlette.concurrency import run_in_threadpool
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator
from sqlalchemy import text

from app.core.authorization import Permission
from app.core.dependencies import get_current_user, require_permission, require_roles
from app.db.database import get_db

router = APIRouter()
ReviewStatus = Literal["pending_review", "verified", "flagged"]


class Review(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    status: ReviewStatus
    remark: str = Field(default="", max_length=4000)


async def audit_change(db, user_id, resource, record_id, action, previous, current):
    changes = {key: {"old": previous.get(key), "new": value}
               for key, value in current.items() if previous.get(key) != value}
    if changes:
        await db.execute(text("""
            INSERT INTO audit_events(actor_id, resource, record_id, action, changes, source)
            VALUES (:actor, :resource, :id, :action, CAST(:changes AS jsonb), 'api')
        """), {"actor": user_id, "resource": resource, "id": record_id,
               "action": action, "changes": json.dumps(changes)})


@router.get("/interactions/{interaction_id}/compliance")
async def read_review(interaction_id: int, user=Depends(get_current_user), db=Depends(get_db)):
    if user.role not in {"admin", "sales_manager", "compliance_officer"}:
        raise HTTPException(403, "Internal compliance review")
    result = await db.execute(text("""
        SELECT coalesce(r.status, 'pending_review') AS status, coalesce(r.remark, '') AS remark,
               r.updated_at, u.name AS reviewer
        FROM interactions i LEFT JOIN interaction_reviews r ON r.interaction_id=i.id
        LEFT JOIN users u ON u.id=r.reviewer_id WHERE i.id=:id
    """), {"id": interaction_id})
    row = result.mappings().first()
    if row is None:
        raise HTTPException(404, "Interaction not found")
    return row


@router.put("/interactions/{interaction_id}/compliance")
async def save_review(interaction_id: int, review: Review,
                      user=Depends(require_permission(Permission.COMPLIANCE_REVIEW)), db=Depends(get_db)):
    if review.status == "flagged" and not review.remark:
        raise HTTPException(422, "Add a remark explaining the flag")
    params = {"id": interaction_id, "actor": user.id, **review.model_dump()}
    if await db.scalar(text("SELECT id FROM interactions WHERE id=:id FOR UPDATE"), params) is None:
        raise HTTPException(404, "Interaction not found")
    previous = (await db.execute(text(
        "SELECT status, remark FROM interaction_reviews WHERE interaction_id=:id"
    ), params)).mappings().first()
    await db.execute(text("""
        INSERT INTO interaction_reviews(interaction_id, status, remark, reviewer_id)
        VALUES (:id, :status, :remark, :actor)
        ON CONFLICT(interaction_id) DO UPDATE SET status=excluded.status, remark=excluded.remark,
            reviewer_id=excluded.reviewer_id, updated_at=now()
    """), params)
    await audit_change(db, user.id, "interaction_reviews", interaction_id, "UPDATE" if previous else "INSERT",
                       {"status": (previous or {}).get("status"), "remark_changed": False},
                       {"status": review.status, "remark_changed": review.remark != (previous or {}).get("remark", "")})
    await db.commit()
    return await read_review(interaction_id, user, db)


MAX_PHOTO_BYTES = 3 * 1024 * 1024


def normalize_photo(encoded: str) -> bytes:
    try:
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > MAX_PHOTO_BYTES:
            raise HTTPException(413, "Photo must be 3 MB or smaller")
        with Image.open(BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as source:
            if source.width * source.height > 16_000_000:
                raise HTTPException(422, "Photo exceeds 16 megapixels")
            image = ImageOps.exif_transpose(source).convert("RGBA")
            image.thumbnail((960, 960))
            background = Image.new("RGB", image.size, "white")
            background.paste(image, mask=image.getchannel("A"))
            output = BytesIO()
            background.save(output, "JPEG", quality=85)
            return output.getvalue()
    except (binascii.Error, OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError):
        raise HTTPException(422, "Upload a valid JPEG, PNG or WebP image") from None


class ProductInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=150)
    pricing: str = Field(default="", max_length=150)
    specifications: str = Field(default="", max_length=6000)
    brochure_url: HttpUrl | None = None
    photo: str | None = Field(None, max_length=MAX_PHOTO_BYTES * 4 // 3)

    @field_validator("brochure_url")
    @classmethod
    def secure_link(cls, value):
        if value and (value.scheme != "https" or value.username or value.password):
            raise ValueError("Use an HTTPS brochure link")
        return value


class ProductDecision(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    status: Literal["approved", "rejected"]
    remark: str = Field(default="", max_length=4000)


PRODUCT_READ_ROLES = ("admin", "compliance_officer", "sales_manager", "field_representative")


@router.get("/products")
async def products(
    page: int = Query(1, ge=1, le=100000),
    q: str = Query("", max_length=150),
    status: Literal["pending_review", "approved", "rejected"] | None = None,
    user=Depends(require_roles(*PRODUCT_READ_ROLES)),
    db=Depends(get_db),
):
    internal = user.role in {"admin", "compliance_officer"}
    if not internal and status not in (None, "approved"):
        raise HTTPException(403, "Only approved products are visible")
    query = q.strip()
    id_text = query.removeprefix("#")
    product_id = None
    if id_text.isascii() and id_text.isdecimal() and len(id_text) <= 10:
        value = int(id_text)
        if 0 < value <= 2147483647:
            product_id = value
    rows = (await db.execute(text("""
        SELECT id, name, pricing, specifications, brochure_url, status,
               CASE WHEN :internal THEN remark ELSE '' END AS remark,
               photo IS NOT NULL AS has_photo
        FROM products
        WHERE (id = :product_id OR strpos(lower(name), lower(:q)) > 0)
          AND (CAST(:status AS text) IS NULL OR status=:status)
        ORDER BY id DESC LIMIT 21 OFFSET :offset
    """), {"offset": (page - 1) * 20, "q": query, "product_id": product_id,
           "status": status if internal else "approved", "internal": internal})).mappings().all()
    return {"items": rows[:20], "has_more": len(rows) > 20}


@router.post("/products", status_code=201)
async def add_product(product: ProductInput, user=Depends(require_roles("admin")), db=Depends(get_db)):
    values = product.model_dump(mode="json", exclude={"photo"})
    values["photo"] = await run_in_threadpool(normalize_photo, product.photo) if product.photo else None
    product_id = await db.scalar(text("""
        INSERT INTO products(name, pricing, specifications, brochure_url, photo)
        VALUES (:name, :pricing, :specifications, :brochure_url, :photo) RETURNING id
    """), values)
    await audit_change(db, user.id, "products", product_id, "INSERT", {}, {"name": product.name})
    await db.commit()
    return {"id": product_id}


@router.get("/products/{product_id}/photo")
async def product_photo(product_id: int, user=Depends(require_roles(*PRODUCT_READ_ROLES)), db=Depends(get_db)):
    photo = await db.scalar(text("""
        SELECT photo FROM products WHERE id=:id AND (:internal OR status='approved')
    """), {"id": product_id, "internal": user.role in {"admin", "compliance_officer"}})
    if photo is None:
        raise HTTPException(404, "Photo not found")
    return {"image": base64.b64encode(photo).decode("ascii")}


@router.put("/products/{product_id}")
async def edit_product(product_id: int, product: ProductInput,
                       user=Depends(require_roles("admin")), db=Depends(get_db)):
    values = product.model_dump(mode="json", exclude={"photo"})
    photo = await run_in_threadpool(normalize_photo, product.photo) if product.photo else None
    previous = (await db.execute(text("""
        SELECT name, pricing, specifications, brochure_url, status, photo FROM products
        WHERE id=:id FOR UPDATE
    """), {"id": product_id})).mappings().first()
    if previous is None:
        raise HTTPException(404, "Product not found")
    changed = any(previous[key] != value for key, value in values.items())
    photo_changed = photo is not None and photo != previous["photo"]
    if changed or photo_changed:
        await db.execute(text("""
            UPDATE products SET name=:name, pricing=:pricing, specifications=:specifications,
                brochure_url=:brochure_url, photo=coalesce(:photo, photo), status='pending_review', remark=''
            WHERE id=:id
        """), {**values, "photo": photo, "id": product_id})
        await audit_change(db, user.id, "products", product_id, "UPDATE",
                           {**dict(previous), "photo_changed": False},
                           {**values, "status": "pending_review", "photo_changed": photo_changed})
    await db.commit()
    return {"id": product_id}


@router.put("/products/{product_id}/compliance")
async def review_product(product_id: int, decision: ProductDecision,
                         user=Depends(require_permission(Permission.COMPLIANCE_REVIEW)), db=Depends(get_db)):
    params = {"id": product_id, **decision.model_dump()}
    previous = (await db.execute(text("SELECT status, remark FROM products WHERE id=:id FOR UPDATE"), params)).mappings().first()
    if previous is None:
        raise HTTPException(404, "Product not found")
    await db.execute(text("UPDATE products SET status=:status, remark=:remark WHERE id=:id"), params)
    await audit_change(db, user.id, "products", product_id, "UPDATE", {"status": previous["status"], "remark_changed": False}, {"status": decision.status,
                       "remark_changed": decision.remark != previous["remark"]})
    await db.commit()
    return {"status": decision.status}
