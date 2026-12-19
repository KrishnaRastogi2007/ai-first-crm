"""Product catalog, approval and protected photo access."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query

from app.core.authorization import Permission
from app.core.dependencies import require_permission, require_roles
from app.db.database import get_db
from app.modules.product.repository import ProductRepository
from app.modules.product.schemas import ProductDecision, ProductEdit, ProductInput
from app.modules.product.service import ProductService

router = APIRouter()
ProductID = Annotated[int, Path(gt=0, le=2147483647)]
PRODUCT_READ_ROLES = (
    "admin",
    "compliance_officer",
    "sales_manager",
    "field_representative",
)


def get_service(db=Depends(get_db)) -> ProductService:
    return ProductService(ProductRepository(db))


@router.get("/products")
async def products(
    page: int = Query(1, ge=1, le=100000),
    q: str = Query("", max_length=150),
    status: Literal["pending_review", "approved", "rejected"] | None = None,
    user=Depends(require_roles(*PRODUCT_READ_ROLES)),
    service: ProductService = Depends(get_service),
):
    return await service.products(page, q, status, user)


@router.post("/products", status_code=201)
async def add_product(
    product: ProductInput,
    user=Depends(require_roles("admin")),
    service: ProductService = Depends(get_service),
):
    return await service.add_product(product, user)


@router.get("/products/{product_id}/photo")
async def product_photo(
    product_id: ProductID,
    version: int | None = Query(None, gt=0, le=2147483647),
    user=Depends(require_roles(*PRODUCT_READ_ROLES)),
    service: ProductService = Depends(get_service),
):
    return await service.product_photo(product_id, version, user)


@router.put("/products/{product_id}")
async def edit_product(
    product_id: ProductID,
    product: ProductEdit,
    user=Depends(require_roles("admin")),
    service: ProductService = Depends(get_service),
):
    return await service.edit_product(product_id, product, user)


@router.put("/products/{product_id}/compliance")
async def review_product(
    product_id: ProductID,
    decision: ProductDecision,
    user=Depends(require_permission(Permission.COMPLIANCE_REVIEW)),
    service: ProductService = Depends(get_service),
):
    return await service.review_product(product_id, decision, user)


@router.delete("/products/{product_id}", status_code=204)
async def remove_product(
    product_id: ProductID,
    version: int = Query(..., gt=0, le=2147483647),
    user=Depends(require_roles("admin")),
    service: ProductService = Depends(get_service),
):
    await service.remove_product(product_id, version, user)
