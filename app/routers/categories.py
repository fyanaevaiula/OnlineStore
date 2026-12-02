from fastapi import APIRouter, Depends, HTTPException, status
from loguru import logger
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_admin
from app.cache import get_cached, set_cached
from app.config import CACHE_TTL
from app.db_depends import get_async_db
from app.models.categories import Category as CategoryModel
from app.models.users import User as UserModel
from app.redis_depends import get_redis
from app.schemas import Category as CategorySchema
from app.schemas import CategoryCreate

# Создаём маршрутизатор с префиксом и тегом
router = APIRouter(
    prefix="/categories",
    tags=["categories"],
)


@router.get("/", response_model=list[CategorySchema])
async def get_all_categories(
    db: AsyncSession = Depends(get_async_db),
    redis_client=Depends(get_redis),
):
    """
    Возвращает список всех активных категорий (с кэшированием в Redis).
    """
    cached = await get_cached(redis_client, "cache:categories")
    if cached:
        logger.info(
            f"Cache HIT for categories: cache:categories (cached since {cached['age']:.2f}s ago)"
        )
        return cached["data"]

    logger.info("Cache MISS for categories: cache:categories")

    stmt = select(CategoryModel).where(CategoryModel.is_active == True)
    categories = (await db.execute(stmt)).scalars().all()
    result = [
        {"id": c.id, "name": c.name, "is_active": c.is_active} for c in categories
    ]

    await set_cached(redis_client, "cache:categories", result, CACHE_TTL)

    return result


@router.post("/", response_model=CategorySchema, status_code=status.HTTP_201_CREATED)
async def create_category(
    category: CategoryCreate,
    current_user: UserModel = Depends(get_current_admin),
    db: AsyncSession = Depends(get_async_db),
    redis_client=Depends(get_redis),
):
    """
    Создаёт новую категорию.
    Доступ: Только администраторы.
    """
    # Создание новой категории
    db_category = CategoryModel(
        name=category.name,
        is_active=True,
    )
    db.add(db_category)
    await db.commit()
    await db.refresh(db_category)

    # Инвалидация кэша категорий
    await redis_client.delete("cache:categories")

    return db_category


@router.put("/{category_id}", response_model=CategorySchema)
async def update_category(
    category_id: int,
    category: CategoryCreate,
    current_user: UserModel = Depends(get_current_admin),
    db: AsyncSession = Depends(get_async_db),
    redis_client=Depends(get_redis),
):
    """
    Обновляет категорию по её ID.
    Доступ: Только администраторы.
    """
    # Проверка существования категории
    stmt = select(CategoryModel).where(
        CategoryModel.id == category_id, CategoryModel.is_active == True
    )
    db_category = (await db.execute(stmt)).scalars().first()
    if db_category is None:
        raise HTTPException(status_code=404, detail="Category not found")

    # Обновление категории
    db_category.name = category.name
    await db.commit()
    await db.refresh(db_category)

    # Инвалидация кэша категорий
    await redis_client.delete("cache:categories")

    return db_category


@router.delete("/{category_id}", status_code=status.HTTP_200_OK)
async def delete_category(
    category_id: int,
    current_user: UserModel = Depends(get_current_admin),
    db: AsyncSession = Depends(get_async_db),
    redis_client=Depends(get_redis),
):
    """
    Логически удаляет категорию по её ID, устанавливая is_active=False.
    Доступ: Только администраторы.
    """
    # Проверка существования активной категории
    stmt = select(CategoryModel).where(
        CategoryModel.id == category_id, CategoryModel.is_active == True
    )
    category = (await db.execute(stmt)).scalars().first()
    if category is None:
        raise HTTPException(status_code=404, detail="Category not found")

    # Логическое удаление категории (установка is_active=False)
    await db.execute(
        update(CategoryModel)
        .where(CategoryModel.id == category_id)
        .values(is_active=False)
    )
    await db.commit()

    # Инвалидация кэша категорий
    await redis_client.delete("cache:categories")

    return {"status": "success", "message": "Category marked as inactive"}
