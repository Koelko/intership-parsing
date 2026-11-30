import os
from datetime import datetime
from sqlalchemy import String, UniqueConstraint, func, Text
from sqlalchemy.dialects.postgresql import JSONB, insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from models import Vacancy
class Base(DeclarativeBase):
    pass

class VacancyORM(Base):
    __tablename__ = "vacancies"
    __table_args__ = (UniqueConstraint("source", "external_id", name="uq_source_external_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(100))
    external_id: Mapped[str] = mapped_column(String(100))
    title: Mapped[str] = mapped_column(String(255))
    city: Mapped[str | None] = mapped_column(String(255), nullable=True)
    level: Mapped[str | None] = mapped_column(String(100), nullable=True)
    work_formats: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    requirements: Mapped[str | None] = mapped_column(Text, nullable=True)

class VacancyRespository:
    def __init__(self, database_url: str | None = None):
        url = database_url or os.environ["DATABASE_URL"]
        self.engine = create_async_engine(url, echo=False)
        self.session_factory = async_sessionmaker(self.engine, expire_on_commit=False)

    async def init_db(self) -> None:
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def save_new_vacancies(self, vacancies: list[Vacancy]) -> list[Vacancy]:
        if not vacancies:
            return []
        rows = [vac.model_dump() for vac in vacancies]
        stmt = (pg_insert(VacancyORM).values(rows).on_conflict_do_nothing(index_elements=["source", "external_id"])
                .returning(VacancyORM.source, VacancyORM.external_id))
        async with self.session_factory() as session:
            result = await session.execute(stmt)
            await session.commit()
            inserted_keys = {(row.source, row.external_id) for row in result}
        return [vac for vac in vacancies if (vac.source, vac.external_id) in inserted_keys]
    async def close(self) -> None:
        await self.engine.dispose()