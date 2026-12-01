
import asyncio
from sqlalchemy import text
from app.db.database import engine


async def main():
    try:
        async with engine.connect() as conn:
            result = await conn.execute(
                text("""
                    SELECT tablename
                    FROM pg_tables
                    WHERE schemaname = 'public'
                    ORDER BY tablename
                """)
            )

            tables = result.fetchall()

            print("Tables in Neon database:")
            for table in tables:
                print("-", table[0])

    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
