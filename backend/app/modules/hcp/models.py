from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, func, select
from sqlalchemy.orm import Mapped, column_property, mapped_column, relationship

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

    registration_number: Mapped[str | None] = mapped_column(String(100))
    registration_source: Mapped[str | None] = mapped_column(String(200))

    specialty: Mapped[str | None] = mapped_column(String(150), index=True)
    specializations: Mapped[list["Specialization"]] = relationship(
        secondary="hcp_specializations",
        lazy="selectin",
        order_by="Specialization.name",
        passive_deletes=True,
    )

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


class Specialization(Base):
    __tablename__ = "specializations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(150), unique=True)

    __table_args__ = (Index("uq_specializations_name_lower", func.lower(name), unique=True),)


class HCPSpecialization(Base):
    __tablename__ = "hcp_specializations"

    hcp_id: Mapped[int] = mapped_column(
        ForeignKey("hcps.id", ondelete="CASCADE"), primary_key=True
    )
    specialization_id: Mapped[int] = mapped_column(
        ForeignKey("specializations.id"), primary_key=True, index=True
    )
