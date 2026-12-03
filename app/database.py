from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

# Строка подключения для SQLite (async)
DATABASE_URL = "sqlite+aiosqlite:///data/ecommerce.db"

# Создаём асинхронный Engine
engine = create_async_engine(DATABASE_URL, echo=True)

# Настраиваем асинхронную фабрику сессий
async_session_factory = async_sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False
)

# Базовый класс для моделей
class Base(DeclarativeBase):
    pass
