from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session_factory


async def get_async_db() -> AsyncGenerator[AsyncSession, None]:
    """
    Зависимость для получения асинхронной сессии базы данных.
    Создаёт новую сессию для каждого запроса и закрывает её после обработки.
    """
    async with async_session_factory() as session:
        try:
            yield session
        finally:
            await session.close()
