from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from loguru import logger
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth import get_current_buyer
from app.cache import get_cached, set_cached
from app.config import CACHE_TTL
from app.db_depends import get_async_db
from app.models.cart_items import CartItem as CartItemModel
from app.models.products import Product as ProductModel
from app.models.users import User as UserModel
from app.redis_depends import get_redis
from app.schemas import (
    Cart as CartSchema,
)
from app.schemas import (
    CartItem as CartItemSchema,
)
from app.schemas import (
    CartItemCreate,
    CartItemUpdate,
)

router = APIRouter(prefix="/cart", tags=["cart"])


async def _ensure_product_available(db: AsyncSession, product_id: int) -> None:
    """
    Проверяет, что товар существует в базе данных, активен и доступен для добавления в корзину.
    """
    result = await db.scalars(
        select(ProductModel).where(
            ProductModel.id == product_id,
            ProductModel.is_active == True,
        )
    )
    product = result.first()
    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found or inactive",
        )


async def _get_cart_item(
    db: AsyncSession, user_id: int, product_id: int
) -> CartItemModel | None:
    """
    Ищет товар в корзине текущего пользователя.
    """
    result = await db.execute(
        select(CartItemModel)
        .options(selectinload(CartItemModel.product))
        .where(
            CartItemModel.user_id == user_id,
            CartItemModel.product_id == product_id,
        )
    )
    return result.scalars().unique().first()


async def _invalidate_cart_cache(redis_client, user_id: int):
    """
    Инвалидирует кэш корзины пользователя.
    """
    await redis_client.delete(f"cache:cart:user:{user_id}")


@router.get("/", response_model=CartSchema)
async def get_cart(
    db: AsyncSession = Depends(get_async_db),
    current_user: UserModel = Depends(get_current_buyer),
    redis_client=Depends(get_redis),
):
    """
    Возвращает содержимое корзины текущего пользователя (с кэшированием в Redis).
    Доступ: Только аутентифицированные пользователи с ролью 'buyer'.
    """
    cache_key = f"cache:cart:user:{current_user.id}"

    cached = await get_cached(redis_client, cache_key)
    if cached:
        logger.info(
            f"Cache HIT for cart: {cache_key} (cached since {cached['age']:.2f}s ago)"
        )
        return cached["data"]

    logger.info(f"Cache MISS for cart: {cache_key}")

    try:
        result = await db.execute(
            select(CartItemModel)
            .options(selectinload(CartItemModel.product))
            .where(CartItemModel.user_id == current_user.id)
            .order_by(CartItemModel.id)
        )
        items = result.scalars().unique().all()

        if not items:
            result_data = {
                "user_id": current_user.id,
                "items": [],
                "total_quantity": 0,
                "total_price": 0.0,
            }
        else:
            total_quantity = sum(item.quantity for item in items)
            total_price = Decimal(0)
            for item in items:
                price = Decimal(str(item.product.price)) if item.product.price is not None else Decimal(0)
                total_price += Decimal(str(item.quantity)) * price
            total_price = float(total_price.quantize(Decimal("0.01")))

            result_data = {
                "user_id": current_user.id,
                "items": items,
                "total_quantity": total_quantity,
                "total_price": total_price,
            }

        # Кэшируем результат
        await set_cached(redis_client, cache_key, result_data, CACHE_TTL)

        return result_data
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error getting cart: {e!s}",
        )


@router.post(
    "/items", response_model=CartItemSchema, status_code=status.HTTP_201_CREATED
)
async def add_item_to_cart(
    payload: CartItemCreate,
    db: AsyncSession = Depends(get_async_db),
    current_user: UserModel = Depends(get_current_buyer),
    redis_client=Depends(get_redis),
):
    """
    Добавляет товар в корзину пользователя или увеличивает его количество.
    Доступ: Только аутентифицированные пользователи с ролью 'buyer'.
    """
    await _ensure_product_available(db, payload.product_id)

    cart_item = await _get_cart_item(db, current_user.id, payload.product_id)
    if cart_item:
        cart_item.quantity += payload.quantity
    else:
        cart_item = CartItemModel(
            user_id=current_user.id,
            product_id=payload.product_id,
            quantity=payload.quantity,
        )
        db.add(cart_item)

    await db.commit()
    updated_item = await _get_cart_item(db, current_user.id, payload.product_id)

    # Инвалидация кэша корзины
    await _invalidate_cart_cache(redis_client, current_user.id)

    return updated_item


@router.put("/items/{product_id}", response_model=CartItemSchema)
async def update_cart_item(
    product_id: int,
    payload: CartItemUpdate,
    db: AsyncSession = Depends(get_async_db),
    current_user: UserModel = Depends(get_current_buyer),
    redis_client=Depends(get_redis),
):
    """
    Обновляет количество товара в корзине пользователя.
    Доступ: Только аутентифицированные пользователи с ролью 'buyer'.
    """
    await _ensure_product_available(db, product_id)

    cart_item = await _get_cart_item(db, current_user.id, product_id)
    if not cart_item:
        raise HTTPException(status_code=404, detail="Cart item not found")

    cart_item.quantity = payload.quantity
    await db.commit()
    updated_item = await _get_cart_item(db, current_user.id, product_id)

    # Инвалидация кэша корзины
    await _invalidate_cart_cache(redis_client, current_user.id)

    return updated_item


@router.delete("/items/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_item_from_cart(
    product_id: int,
    db: AsyncSession = Depends(get_async_db),
    current_user: UserModel = Depends(get_current_buyer),
    redis_client=Depends(get_redis),
):
    """
    Удаляет товар из корзины.
    Доступ: Только аутентифицированные пользователи с ролью 'buyer'.
    """
    cart_item = await _get_cart_item(db, current_user.id, product_id)
    if not cart_item:
        raise HTTPException(status_code=404, detail="Cart item not found")

    await db.delete(cart_item)
    await db.commit()

    # Инвалидация кэша корзины
    await _invalidate_cart_cache(redis_client, current_user.id)

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/", status_code=status.HTTP_204_NO_CONTENT)
async def clear_cart(
    db: AsyncSession = Depends(get_async_db),
    current_user: UserModel = Depends(get_current_buyer),
    redis_client=Depends(get_redis),
):
    """
    Полная очистка корзины.
    Доступ: Только аутентифицированные пользователи с ролью 'buyer'.
    """
    await db.execute(
        delete(CartItemModel).where(CartItemModel.user_id == current_user.id)
    )
    await db.commit()

    # Инвалидация кэша корзины
    await _invalidate_cart_cache(redis_client, current_user.id)

    return Response(status_code=status.HTTP_204_NO_CONTENT)
