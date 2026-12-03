from collections.abc import AsyncGenerator
from decimal import Decimal

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import ALGORITHM, SECRET_KEY
from app.database import Base

# ---------------------------------------------------------------------------
# Движок и сессия для тестовой БД
# ---------------------------------------------------------------------------

TEST_DATABASE_URL = "sqlite+aiosqlite:///./test_ecommerce.db"

engine = create_async_engine(TEST_DATABASE_URL, echo=False)
test_async_session_factory = async_sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False
)


# ---------------------------------------------------------------------------
# Очистка БД
# ---------------------------------------------------------------------------

async def _clear_db(session):
    """Очищает все таблицы."""
    from app.models.cart_items import CartItem
    from app.models.categories import Category
    from app.models.orders import Order, OrderItem
    from app.models.products import Product
    from app.models.reviews import Review
    from app.models.users import User

    await session.execute(delete(CartItem))
    await session.execute(delete(OrderItem))
    await session.execute(delete(Order))
    await session.execute(delete(Review))
    await session.execute(delete(Product))
    await session.execute(delete(Category))
    await session.execute(delete(User))
    await session.commit()


# ---------------------------------------------------------------------------
# Фабрика токенов
# ---------------------------------------------------------------------------

def create_test_token(email: str, role: str, user_id: int) -> str:
    """Создаёт JWT-токен для тестовой аутентификации."""
    from datetime import datetime, timedelta, timezone

    import jwt

    expire = datetime.now(timezone.utc) + timedelta(minutes=30)
    payload = {
        "sub": email,
        "role": role,
        "id": user_id,
        "exp": expire,
        "token_type": "access",
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


# ---------------------------------------------------------------------------
# Хелперы
# ---------------------------------------------------------------------------

def auth_header(token: str) -> dict:
    """Возвращает заголовок авторизации."""
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# Фикстура клиента FastAPI (session-scoped, non-generator)
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture(scope="session")
async def client() -> AsyncClient:
    """Создаёт асинхронный HTTP-клиент для тестирования API."""
    from unittest.mock import AsyncMock

    from app.db_depends import get_async_db
    from app.main import app
    from app.redis_depends import get_redis

    mock_redis = AsyncMock()
    mock_redis.get = AsyncMock(return_value=None)
    mock_redis.setex = AsyncMock(return_value=True)
    mock_redis.delete = AsyncMock(return_value=1)
    mock_redis.scan = AsyncMock(return_value=(0, []))

    async def mock_get_redis():
        return mock_redis

    app.dependency_overrides[get_redis] = mock_get_redis

    # Мокаем Celery-задачи отправки email
    from app.email_service import send_order_confirmation_email, send_welcome_email

    send_welcome_email.delay = lambda email, name="": {
        "status": "sent",
        "to": email,
    }
    send_order_confirmation_email.delay = lambda email, order_id, total: {
        "status": "sent",
        "to": email,
        "order_id": order_id,
    }

    # Переопределяем зависимость get_async_db чтобы использовать тестовую БД
    async def mock_get_async_db() -> AsyncGenerator[AsyncSession, None]:
        async with test_async_session_factory() as session:
            yield session

    app.dependency_overrides[get_async_db] = mock_get_async_db

    transport = ASGITransport(app=app)
    ac = AsyncClient(transport=transport, base_url="http://test")
    await ac.__aenter__()
    yield ac
    await ac.__aexit__(None, None, None)

    # Убираем переопределения
    if get_redis in app.dependency_overrides:
        del app.dependency_overrides[get_redis]
    if get_async_db in app.dependency_overrides:
        del app.dependency_overrides[get_async_db]


# ---------------------------------------------------------------------------
# Фикстура сессии БД (не-генератор, создаёт таблицы внутри)
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def db_session() -> AsyncSession:
    """Создаёт сессию БД, создаёт таблицы, очищает, возвращает сессию."""
    # Создаём таблицы один раз через engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with test_async_session_factory() as session:
        await _clear_db(session)
        yield session
        await _clear_db(session)
        await session.rollback()


# ---------------------------------------------------------------------------
# Фикстуры пользователей
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def admin_user(db_session) -> dict:
    """Создаёт тестового администратора."""
    from app.auth import hash_password
    from app.models.users import User as UserModel

    user = UserModel(
        email="admin@test.com",
        hashed_password=hash_password("12345678"),
        role="admin",
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)

    token = create_test_token("admin@test.com", "admin", user.id)
    return {"user": user, "token": token}


@pytest_asyncio.fixture
async def seller_user(db_session) -> dict:
    """Создаёт тестового продавца."""
    from app.auth import hash_password
    from app.models.users import User as UserModel

    user = UserModel(
        email="seller@test.com",
        hashed_password=hash_password("12345678"),
        role="seller",
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)

    token = create_test_token("seller@test.com", "seller", user.id)
    return {"user": user, "token": token}


@pytest_asyncio.fixture
async def buyer_user(db_session) -> dict:
    """Создаёт тестового покупателя."""
    from app.auth import hash_password
    from app.models.users import User as UserModel

    user = UserModel(
        email="buyer@test.com",
        hashed_password=hash_password("12345678"),
        role="buyer",
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)

    token = create_test_token("buyer@test.com", "buyer", user.id)
    return {"user": user, "token": token}


@pytest_asyncio.fixture
async def buyer_user2(db_session) -> dict:
    """Создаёт второго тестового покупателя."""
    from app.auth import hash_password
    from app.models.users import User as UserModel

    user = UserModel(
        email="buyer2@test.com",
        hashed_password=hash_password("12345678"),
        role="buyer",
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)

    token = create_test_token("buyer2@test.com", "buyer", user.id)
    return {"user": user, "token": token}


# ---------------------------------------------------------------------------
# Фикстуры сущностей
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def test_category(db_session) -> dict:
    """Создаёт тестовую категорию."""
    from app.models.categories import Category as CategoryModel

    category = CategoryModel(name="Electronics", is_active=True)
    db_session.add(category)
    await db_session.commit()
    await db_session.refresh(category)
    return category


@pytest_asyncio.fixture
async def test_product(db_session, test_category, seller_user) -> dict:
    """Создаёт тестовый товар."""
    from app.models.products import Product as ProductModel

    product = ProductModel(
        name="Laptop",
        description="Gaming laptop",
        price=Decimal("999.99"),
        stock=10,
        category_id=test_category.id,
        seller_id=seller_user["user"].id,
        is_active=True,
    )
    db_session.add(product)
    await db_session.commit()
    await db_session.refresh(product)
    return product


@pytest_asyncio.fixture
async def test_product2(db_session, test_category, seller_user) -> dict:
    """Создаёт второй тестовый товар."""
    from app.models.products import Product as ProductModel

    product = ProductModel(
        name="Mouse",
        description="Wireless mouse",
        price=Decimal("29.99"),
        stock=50,
        category_id=test_category.id,
        seller_id=seller_user["user"].id,
        is_active=True,
    )
    db_session.add(product)
    await db_session.commit()
    await db_session.refresh(product)
    return product
