"""Business rules for product."""

import asyncio
import base64
import binascii
from io import BytesIO

from fastapi import HTTPException
from PIL import Image, ImageOps
from starlette.concurrency import run_in_threadpool

from app.modules.product.repository import ProductRepository
from app.modules.product.schemas import (
    MAX_PHOTO_BYTES,
    ProductDecision,
    ProductEdit,
    ProductInput,
)

photo_slots = asyncio.Semaphore(2)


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
    except (
        binascii.Error,
        OSError,
        ValueError,
        SyntaxError,
        Image.DecompressionBombError,
    ):
        raise HTTPException(422, "Upload a valid JPEG, PNG or WebP image") from None


async def prepare_photo(encoded):
    if encoded is None:
        return None
    async with photo_slots:
        return await run_in_threadpool(normalize_photo, encoded)


class ProductService:
    def __init__(self, repository: ProductRepository):
        self.repository = repository

    async def products(self, page, q, status, user):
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
        rows = await self.repository.search(
            {
                "offset": (page - 1) * 20,
                "q": query,
                "product_id": product_id,
                "status": status if internal else "approved",
                "internal": internal,
            }
        )
        return {"items": rows[:20], "has_more": len(rows) > 20}

    async def check_duplicate(self, values, product_id=None):
        # Serialize competing submissions for the same name, including first inserts.
        # Different strengths/specifications may legitimately share a name.
        await self.repository.lock_name({"name": values["name"]})
        duplicate = await self.repository.find_duplicate(
            {
                "name": values["name"],
                "specifications": values["specifications"],
                "id": product_id,
            }
        )
        if duplicate is not None:
            raise HTTPException(
                409,
                f"Same name and specifications as Product ID {duplicate}. Edit that product instead.",
            )

    async def lock_product(self, product_id, version):
        row = await self.repository.get_for_update({"id": product_id})
        if row is None:
            raise HTTPException(404, "Product not found")
        if row["version"] != version:
            raise HTTPException(
                409,
                "This product changed. Refresh the catalog and check the latest details.",
            )
        return row

    async def add_product(self, product: ProductInput, user):
        values = product.model_dump(mode="json", exclude={"photo"})
        photo = await prepare_photo(product.photo)
        await self.check_duplicate(values)
        product_id = await self.repository.insert({**values, "photo": photo})
        await self.repository.audit_change(
            user.id,
            "products",
            product_id,
            "INSERT",
            {},
            {**values, "status": "pending_review", "has_photo": photo is not None},
        )
        await self.repository.commit()
        return {"id": product_id, "version": 1, "status": "pending_review"}

    async def product_photo(self, product_id, version, user):
        photo = await self.repository.get_photo(
            {
                "id": product_id,
                "version": version,
                "internal": user.role in {"admin", "compliance_officer"},
            }
        )
        if photo is None:
            raise HTTPException(404, "Photo not found")
        return {"image": base64.b64encode(photo).decode("ascii")}

    async def edit_product(self, product_id, product: ProductEdit, user):
        if product.remove_photo and product.photo is not None:
            raise HTTPException(422, "Choose either replace or remove photo")
        photo = await prepare_photo(product.photo)
        previous = await self.lock_product(product_id, product.version)
        values = product.model_dump(
            mode="json",
            exclude_unset=True,
            exclude={"photo", "remove_photo", "version"},
        )
        if photo is None and not product.remove_photo:
            photo = previous["photo"]
        photo_changed = photo != previous["photo"]
        changed = {key for key, value in values.items() if previous[key] != value}
        if not changed and not photo_changed:
            return {
                "id": product_id,
                "version": product.version,
                "status": previous["status"],
            }
        fields = {
            key: values.get(key, previous[key])
            for key in ("name", "pricing", "specifications", "brochure_url")
        }
        if changed & {"name", "specifications"}:
            await self.check_duplicate(fields, product_id)
        await self.repository.update_details(
            {**fields, "photo": photo, "id": product_id}
        )
        await self.repository.audit_change(
            user.id,
            "products",
            product_id,
            "UPDATE",
            {
                **previous,
                "photo_changed": False,
                "has_photo": previous["photo"] is not None,
            },
            {
                **fields,
                "status": "pending_review",
                "photo_changed": photo_changed,
                "has_photo": photo is not None,
                "version": product.version + 1,
            },
        )
        await self.repository.commit()
        return {
            "id": product_id,
            "version": product.version + 1,
            "status": "pending_review",
        }

    async def review_product(self, product_id, decision: ProductDecision, user):
        if decision.status == "rejected" and not decision.remark:
            raise HTTPException(422, "Give a reason for rejection")
        if chr(0) in decision.remark:
            raise HTTPException(422, "Invalid remark")
        previous = await self.lock_product(product_id, decision.version)
        remark_changed = decision.remark != previous["remark"]
        if previous["status"] == decision.status and not remark_changed:
            return {"status": decision.status, "version": decision.version}
        await self.repository.update_review({"id": product_id, **decision.model_dump()})
        await self.repository.audit_change(
            user.id,
            "products",
            product_id,
            "UPDATE",
            {
                "status": previous["status"],
                "remark_changed": False,
                "version": decision.version,
            },
            {
                "status": decision.status,
                "remark_changed": remark_changed,
                "version": decision.version + 1,
            },
        )
        await self.repository.commit()
        return {"status": decision.status, "version": decision.version + 1}

    async def remove_product(self, product_id, version, user):
        previous = await self.lock_product(product_id, version)
        # Product ID/name snapshots on interactions preserve their history.
        audit_fields = {key: value for key, value in previous.items() if key != "photo"}
        audit_fields["has_photo"] = previous["photo"] is not None
        await self.repository.remove(product_id)
        await self.repository.audit_change(
            user.id,
            "products",
            product_id,
            "DELETE",
            audit_fields,
            dict.fromkeys(audit_fields),
        )
        await self.repository.commit()
