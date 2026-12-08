from decimal import Decimal

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class CaseAlert(Base):
    __tablename__ = "case_alerts"
    __table_args__ = (
        CheckConstraint("metric IN ('price', 'roi')", name="ck_case_alerts_metric"),
        UniqueConstraint("chat_id", "case_id", "metric", "threshold", name="uq_case_alerts_rule"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"))
    metric: Mapped[str] = mapped_column(String(5))
    threshold: Mapped[Decimal] = mapped_column(Numeric(14, 2))
