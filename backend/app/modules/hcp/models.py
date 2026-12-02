from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, func, select
from sqlalchemy.orm import Mapped, column_property, mapped_column

from app.db.base import Base
from app.modules.auth.models import Users


class HCP(Base):
    __tablename__ = "hcps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    assigned_to: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    assigned_to_name: Mapped[str | None] = column_property(
        select(Users.name).where(Users.id == assigned_to).correlate_except(Users).scalar_subquery()
    )

    name: Mapped[str] = mapped_column(String(50), nullable=False, index=True)

    specialty: Mapped[str] = mapped_column(String(150), index=True, nullable=False)

    email: Mapped[str | None] = mapped_column(String(50), index=True, nullable=True)

    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)

    organization: Mapped[str | None] = mapped_column(String(100), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
