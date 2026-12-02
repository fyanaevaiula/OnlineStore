from fastapi import APIRouter, Depends, HTTPException, status
from loguru import logger
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_buyer, get_current_user
from app.cache import get_cached, set_cached
from app.config import CACHE_TTL
from app.db_depends import get_async_db
from app.models.products import Product as ProductModel
from app.models.reviews import Review as ReviewModel
from app.models.users import User as UserModel
from app.redis_depends import get_redis
from app.schemas import Review, ReviewCreate

router = APIRouter(
    prefix="/reviews",
    tags=["reviews"],
)


async def update_product_rating(db: AsyncSession, product_id: int):
    """
    Пересчитывает средний рейтинг товара на основе активных отзывов.
    """
    try:
        result = await db.execute(
            select(func.avg(ReviewModel.grade)).where(
                ReviewModel.product_id == product_id, ReviewModel.is_active == True
            )
        )
        avg_rating = result.scalar()

        if avg_rating is None:
            avg_rating = 0.0

        product = await db.get(ProductModel, product_id)
        if product:
            product.rating = round(float(avg_rating), 2)
    except Exception as e:
        logger.error(f"Error updating product rating: {e!s}", exc_info=True)
        raise


async def _invalidate_review_cache(redis_client, product_id: int | None = None):
    """
    Инвалидирует кэш отзывов.
    """
    if product_id:
        await redis_client.delete(f"cache:reviews:product:{product_id}")
    await redis_client.delete("cache:reviews:all")


@router.get("/", response_model=list[Review])
async def get_all_reviews(
    db: AsyncSession = Depends(get_async_db),
    redis_client=Depends(get_redis),
):
    """
    Возвращает список всех активных отзывов (с кэшированием в Redis).
    Доступ: Разрешён всем.
    """
    cache_key = "cache:reviews:all"

    cached = await get_cached(redis_client, cache_key)
    if cached:
        logger.info(
            f"Cache HIT for reviews all: {cache_key} (cached since {cached['age']:.2f}s ago)"
        )
        return cached["data"]

    logger.info(f"Cache MISS for reviews all: {cache_key}")

    stmt = select(ReviewModel).where(ReviewModel.is_active == True)
    reviews = (await db.execute(stmt)).scalars().all()

    # Кэшируем результат
    await set_cached(redis_client, cache_key, reviews, CACHE_TTL)

    return reviews


@router.get("/products/{product_id}/reviews", response_model=list[Review])
async def get_product_reviews(
    product_id: int,
    db: AsyncSession = Depends(get_async_db),
    redis_client=Depends(get_redis),
):
    """
    Возвращает список активных отзывов для указанного товара (с кэшированием в Redis).
    Доступ: Разрешён всем.
    """
    cache_key = f"cache:reviews:product:{product_id}"

    cached = await get_cached(redis_client, cache_key)
    if cached:
        logger.info(
            f"Cache HIT for reviews product: {cache_key} (cached since {cached['age']:.2f}s ago)"
        )
        return cached["data"]

    logger.info(f"Cache MISS for reviews product: {cache_key}")

    # Проверка существования товара
    stmt = select(ProductModel).where(
        ProductModel.id == product_id, ProductModel.is_active == True
    )
    product = (await db.execute(stmt)).scalars().first()

    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found or inactive",
        )

    # Получение отзывов для товара
    stmt = select(ReviewModel).where(
        ReviewModel.product_id == product_id, ReviewModel.is_active == True
    )
    reviews = (await db.execute(stmt)).scalars().all()

    # Кэшируем результат
    await set_cached(redis_client, cache_key, reviews, CACHE_TTL)

    return reviews


@router.post("/", response_model=Review, status_code=status.HTTP_201_CREATED)
async def create_review(
    review_data: ReviewCreate,
    current_user: UserModel = Depends(get_current_buyer),
    db: AsyncSession = Depends(get_async_db),
    redis_client=Depends(get_redis),
):
    """
    Создаёт новый отзыв для товара.
    Доступ: Только аутентифицированные пользователи с ролью 'buyer'.
    """
    try:
        # Проверка существования товара
        stmt = select(ProductModel).where(
            ProductModel.id == review_data.product_id, ProductModel.is_active == True
        )
        product = (await db.execute(stmt)).scalars().first()

        if product is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Product not found or inactive",
            )

        # Создание отзыва
        db_review = ReviewModel(
            user_id=current_user.id,
            product_id=review_data.product_id,
            comment=review_data.comment if review_data.comment else None,
            grade=review_data.grade,
        )
        db.add(db_review)

        # Пересчёт рейтинга товара
        await update_product_rating(db, review_data.product_id)

        await db.commit()
        await db.refresh(db_review)

        # Инвалидация кэша отзывов
        await _invalidate_review_cache(redis_client, product_id=review_data.product_id)

        return db_review
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error creating review: {e!s}", exc_info=True)
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error creating review: {e!s}",
        )


@router.delete("/{review_id}", status_code=status.HTTP_200_OK)
async def delete_review(
    review_id: int,
    current_user: UserModel = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
    redis_client=Depends(get_redis),
):
    """
    Мягко удаляет отзыв (устанавливает is_active=False).
    Доступ: Автор отзыва или пользователи с ролью 'admin'.
    """
    # Проверка существования отзыва
    stmt = select(ReviewModel).where(
        ReviewModel.id == review_id, ReviewModel.is_active == True
    )
    review = (await db.execute(stmt)).scalars().first()

    if review is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Review not found or already deleted",
        )

    # Проверка прав доступа (автор или админ)
    if review.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions"
        )

    # Пересчёт рейтинга товара
    await update_product_rating(db, review.product_id)

    # Мягкое удаление
    review.is_active = False
    await db.commit()
    await db.refresh(review)

    # Инвалидация кэша отзывов
    await _invalidate_review_cache(redis_client, product_id=review.product_id)

    return {"message": "Review deleted"}
