"""Database queries for product."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.repository import audit_change


class ProductRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def search(self, params: dict):
        result = await self.db.execute(
            text("""
            SELECT id, version, name, pricing, specifications, brochure_url, status,
                   CASE WHEN :internal THEN remark ELSE '' END AS remark,
                   photo IS NOT NULL AS has_photo
            FROM products
            WHERE (id = :product_id OR strpos(lower(name), lower(:q)) > 0)
              AND (CAST(:status AS text) IS NULL OR status=:status)
            ORDER BY (id = :product_id) DESC, id DESC LIMIT 21 OFFSET :offset
        """),
            params,
        )
        return result.mappings().all()

    async def find_duplicate(self, params: dict):
        return await self.db.scalar(
            text("""
            SELECT id FROM products
            WHERE lower(trim(name)) = lower(:name)
              AND lower(trim(specifications)) = lower(:specifications)
              AND id IS DISTINCT FROM CAST(:id AS integer)
            LIMIT 1
        """),
            params,
        )

    async def lock_name(self, params: dict):
        await self.db.execute(
            text("SELECT pg_advisory_xact_lock(241, hashtext(lower(:name)))"), params
        )

    async def get_for_update(self, params: dict):
        result = await self.db.execute(
            text("""
            SELECT version, name, pricing, specifications, brochure_url, status, remark, photo
            FROM products WHERE id=:id FOR UPDATE
        """),
            params,
        )
        return result.mappings().first()

    async def insert(self, params: dict):
        return await self.db.scalar(
            text("""
            INSERT INTO products(name, pricing, specifications, brochure_url, photo)
            VALUES (:name, :pricing, :specifications, :brochure_url, :photo) RETURNING id
        """),
            params,
        )

    async def get_photo(self, params: dict):
        return await self.db.scalar(
            text("""
            SELECT photo FROM products WHERE id=:id AND (:internal OR status='approved')
              AND (CAST(:version AS integer) IS NULL OR version=:version)
        """),
            params,
        )

    async def update_details(self, params: dict):
        await self.db.execute(
            text("""
            UPDATE products SET name=:name, pricing=:pricing, specifications=:specifications,
                brochure_url=:brochure_url, photo=:photo, status='pending_review', remark='', version=version+1
            WHERE id=:id
        """),
            params,
        )

    async def update_review(self, params: dict):
        await self.db.execute(
            text("""
            UPDATE products SET status=:status, remark=:remark, version=version+1 WHERE id=:id
        """),
            params,
        )

    async def remove(self, product_id: int):
        await self.db.execute(
            text("DELETE FROM products WHERE id=:id"), {"id": product_id}
        )

    async def commit(self):
        await self.db.commit()

    async def audit_change(
        self, actor_id, resource, record_id, action, previous, current
    ):
        await audit_change(
            self.db, actor_id, resource, record_id, action, previous, current
        )
