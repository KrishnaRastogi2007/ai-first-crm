"""Product catalog, approval and protected photo access."""
import asyncio
import base64
import binascii
from io import BytesIO
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool

from app.api.v1.compliance import audit_change
from app.core.authorization import Permission
from app.core.dependencies import require_permission, require_roles
from app.db.database import get_db

router = APIRouter()
ProductID = Annotated[int, Path(gt=0, le=2147483647)]
photo_slots = asyncio.Semaphore(2)
MAX_PHOTO_BYTES = 3 * 1024 * 1024


def normalize_photo(encoded: str) -> bytes:
    try:
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > MAX_PHOTO_BYTES:
            raise HTTPException(413, "Photo must be 3 MB or smaller")
        with Image.open(BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as source:
            if source.width * source.height > 16_000_000:
                raise HTTPException(422, "Photo exceeds 16 megapixels")
            if getattr(source, "is_animated", False):
                raise HTTPException(422, "Choose a still product photo")
            source.thumbnail((960, 960))
            image = ImageOps.exif_transpose(source).convert("RGBA")
            background = Image.new("RGB", image.size, "white")
            background.paste(image, mask=image.getchannel("A"))
            output = BytesIO()
            background.save(output, "JPEG", quality=85)
            return output.getvalue()
    except (binascii.Error, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise HTTPException(422, "Upload a valid JPEG, PNG or WebP image") from None


class ProductInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=150)
    pricing: str = Field(default="", max_length=150)
    specifications: str = Field(default="", max_length=6000)
    brochure_url: HttpUrl | None = None
    photo: str | None = Field(None, max_length=MAX_PHOTO_BYTES * 4 // 3)

    @field_validator("name", "pricing", "specifications", check_fields=False)
    @classmethod
    def valid_text(cls, value):
        if chr(0) in value:
            raise ValueError("Invalid text")
        return value

    @field_validator("brochure_url")
    @classmethod
    def secure_link(cls, value):
        if value and (value.scheme != "https" or value.username or value.password or len(str(value)) > 2048):
            raise ValueError("Use an HTTPS brochure link")
        return value


class ProductEdit(ProductInput):
    version: int = Field(gt=0, strict=True)
    remove_photo: bool = False


class ProductDecision(BaseModel):
    version: int = Field(gt=0, strict=True)
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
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
    if chr(0) in query:
        raise HTTPException(422, "Invalid search text")
    id_text = query.removeprefix("#")
    if query.lower().startswith("product id "):
        id_text = query[11:].strip()
    product_id = None
    if id_text.isascii() and id_text.isdecimal() and len(id_text) <= 10:
        value = int(id_text)
        if 0 < value <= 2147483647:
            product_id = value
    rows = (await db.execute(text("""
        SELECT id, version, name, pricing, specifications, brochure_url, status,
               CASE WHEN :internal THEN remark ELSE '' END AS remark,
               photo IS NOT NULL AS has_photo
        FROM products
        WHERE (id = :product_id OR strpos(lower(name), lower(:q)) > 0)
          AND (CAST(:status AS text) IS NULL OR status=:status)
        ORDER BY (id = :product_id) DESC, id DESC LIMIT 21 OFFSET :offset
    """), {"offset": (page - 1) * 20, "q": query, "product_id": product_id,
           "status": status if internal else "approved", "internal": internal})).mappings().all()
    return {"items": rows[:20], "has_more": len(rows) > 20}


async def prepare_photo(encoded):
    if encoded is None:
        return None
    async with photo_slots:
        return await run_in_threadpool(normalize_photo, encoded)


async def check_duplicate(db, values, product_id=None):
    # Serialize competing submissions for the same name, including first inserts.
    # Different strengths/specifications may legitimately share a name.
    await db.execute(text("SELECT pg_advisory_xact_lock(241, hashtext(lower(:name)))"),
                     {"name": values["name"]})
    duplicate = await db.scalar(text("""
        SELECT id FROM products
        WHERE lower(trim(name)) = lower(:name)
          AND lower(trim(specifications)) = lower(:specifications)
          AND id IS DISTINCT FROM CAST(:id AS integer)
        LIMIT 1
    """), {"name": values["name"], "specifications": values["specifications"], "id": product_id})
    if duplicate is not None:
        raise HTTPException(409, f"Same name and specifications as Product ID {duplicate}. Edit that product instead.")


async def lock_product(db, product_id, version):
    row = (await db.execute(text("""
        SELECT version, name, pricing, specifications, brochure_url, status, remark, photo
        FROM products WHERE id=:id FOR UPDATE
    """), {"id": product_id})).mappings().first()
    if row is None:
        raise HTTPException(404, "Product not found")
    if row["version"] != version:
        raise HTTPException(409, "This product changed. Refresh the catalog and check the latest details.")
    return row


@router.post("/products", status_code=201)
async def add_product(product: ProductInput, user=Depends(require_roles("admin")), db=Depends(get_db)):
    values = product.model_dump(mode="json", exclude={"photo"})
    photo = await prepare_photo(product.photo)
    await check_duplicate(db, values)
    product_id = await db.scalar(text("""
        INSERT INTO products(name, pricing, specifications, brochure_url, photo)
        VALUES (:name, :pricing, :specifications, :brochure_url, :photo) RETURNING id
    """), {**values, "photo": photo})
    await audit_change(db, user.id, "products", product_id, "INSERT", {},
                       {**values, "status": "pending_review", "has_photo": photo is not None})
    await db.commit()
    return {"id": product_id, "version": 1, "status": "pending_review"}


@router.get("/products/{product_id}/photo")
async def product_photo(product_id: ProductID, version: int | None = Query(None, gt=0, le=2147483647),
                        user=Depends(require_roles(*PRODUCT_READ_ROLES)), db=Depends(get_db)):
    photo = await db.scalar(text("""
        SELECT photo FROM products WHERE id=:id AND (:internal OR status='approved')
          AND (CAST(:version AS integer) IS NULL OR version=:version)
    """), {"id": product_id, "version": version, "internal": user.role in {"admin", "compliance_officer"}})
    if photo is None:
        raise HTTPException(404, "Photo not found")
    return {"image": base64.b64encode(photo).decode("ascii")}


@router.put("/products/{product_id}")
async def edit_product(product_id: ProductID, product: ProductEdit,
                       user=Depends(require_roles("admin")), db=Depends(get_db)):
    if product.remove_photo and product.photo is not None:
        raise HTTPException(422, "Choose either replace or remove photo")
    photo = await prepare_photo(product.photo)
    previous = await lock_product(db, product_id, product.version)
    values = product.model_dump(mode="json", exclude_unset=True, exclude={"photo", "remove_photo", "version"})
    if photo is None and not product.remove_photo:
        photo = previous["photo"]
    photo_changed = photo != previous["photo"]
    changed = {key for key, value in values.items() if previous[key] != value}
    if not changed and not photo_changed:
        return {"id": product_id, "version": product.version, "status": previous["status"]}
    fields = {key: values.get(key, previous[key]) for key in ("name", "pricing", "specifications", "brochure_url")}
    if changed & {"name", "specifications"}:
        await check_duplicate(db, fields, product_id)
    await db.execute(text("""
        UPDATE products SET name=:name, pricing=:pricing, specifications=:specifications,
            brochure_url=:brochure_url, photo=:photo, status='pending_review', remark='', version=version+1
        WHERE id=:id
    """), {**fields, "photo": photo, "id": product_id})
    await audit_change(db, user.id, "products", product_id, "UPDATE",
                       {**previous, "photo_changed": False, "has_photo": previous["photo"] is not None},
                       {**fields, "status": "pending_review", "photo_changed": photo_changed,
                        "has_photo": photo is not None, "version": product.version + 1})
    await db.commit()
    return {"id": product_id, "version": product.version + 1, "status": "pending_review"}


@router.put("/products/{product_id}/compliance")
async def review_product(product_id: ProductID, decision: ProductDecision,
                         user=Depends(require_permission(Permission.COMPLIANCE_REVIEW)), db=Depends(get_db)):
    if decision.status == "rejected" and not decision.remark:
        raise HTTPException(422, "Give a reason for rejection")
    if chr(0) in decision.remark:
        raise HTTPException(422, "Invalid remark")
    previous = await lock_product(db, product_id, decision.version)
    remark_changed = decision.remark != previous["remark"]
    if previous["status"] == decision.status and not remark_changed:
        return {"status": decision.status, "version": decision.version}
    await db.execute(text("""
        UPDATE products SET status=:status, remark=:remark, version=version+1 WHERE id=:id
    """), {"id": product_id, **decision.model_dump()})
    await audit_change(db, user.id, "products", product_id, "UPDATE",
                       {"status": previous["status"], "remark_changed": False, "version": decision.version},
                       {"status": decision.status, "remark_changed": remark_changed, "version": decision.version + 1})
    await db.commit()
    return {"status": decision.status, "version": decision.version + 1}
