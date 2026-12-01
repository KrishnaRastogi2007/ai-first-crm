
import asyncio
import os

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from app.core.config import settings


async def get_snapshot(url):
    engine = create_async_engine(url)

    try:
        async with engine.connect() as conn:
            # Tables
            result = await conn.execute(text("""
                SELECT tablename
                FROM pg_tables
                WHERE schemaname = 'public'
                ORDER BY tablename
            """))
            tables = [row[0] for row in result.fetchall()]

            # Columns and data types
            result = await conn.execute(text("""
                SELECT table_name, column_name, data_type,
                       udt_name, is_nullable
                FROM information_schema.columns
                WHERE table_schema = 'public'
                ORDER BY table_name, ordinal_position
            """))

            columns = {}
            for row in result.fetchall():
                columns.setdefault(row[0], []).append(tuple(row[1:]))

            # Row counts
            row_counts = {}
            for table in tables:
                result = await conn.execute(
                    text(f'SELECT COUNT(*) FROM public."{table}"')
                )
                row_counts[table] = result.scalar_one()

            # Alembic version
            version = "Not found"
            if "alembic_version" in tables:
                result = await conn.execute(
                    text("SELECT version_num FROM alembic_version")
                )
                version = [row[0] for row in result.fetchall()]

            return {
                "tables": set(tables),
                "columns": columns,
                "row_counts": row_counts,
                "version": version,
            }

    finally:
        await engine.dispose()


async def main():
    local_url = os.environ.get("LOCAL_DATABASE_URL")
    neon_url = settings.DATABASE_URL

    if not local_url:
        raise RuntimeError("LOCAL_DATABASE_URL is not set.")

    local = await get_snapshot(local_url)
    neon = await get_snapshot(neon_url)

    print("\n========== TABLE COMPARISON ==========")
    print("Local tables:", len(local["tables"]))
    print("Neon tables:", len(neon["tables"]))

    print("\nMissing in Neon:")
    print(sorted(local["tables"] - neon["tables"]) or "None")

    print("\nExtra in Neon:")
    print(sorted(neon["tables"] - local["tables"]) or "None")

    print("\n========== COLUMN COMPARISON ==========")
    all_tables = sorted(local["tables"] | neon["tables"])

    for table in all_tables:
        local_columns = local["columns"].get(table, [])
        neon_columns = neon["columns"].get(table, [])

        if local_columns == neon_columns:
            print(f"[SAME] {table}")
        else:
            print(f"[DIFFERENT] {table}")
            print("  Local:", local_columns)
            print("  Neon: ", neon_columns)

    print("\n========== ROW COUNTS ==========")
    print(f"{'TABLE':<25} {'LOCAL':>10} {'NEON':>10}")

    for table in all_tables:
        print(
            f"{table:<25} "
            f"{local['row_counts'].get(table, '-'):>10} "
            f"{neon['row_counts'].get(table, '-'):>10}"
        )

    print("\n========== ALEMBIC VERSIONS ==========")
    print("Local:", local["version"])
    print("Neon: ", neon["version"])


if __name__ == "__main__":
    asyncio.run(main())
