from decimal import Decimal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from loguru import logger
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth import get_current_buyer
from app.cache import get_cached, set_cached
from app.config import CACHE_TTL
from app.db_depends import get_async_db
from app.email_service import send_order_confirmation_email
from app.stock_sync import publish_stock_update
from app.models.cart_items import CartItem as CartItemModel
from app.models.orders import Order as OrderModel
from app.models.orders import OrderItem as OrderItemModel
from app.models.users import User as UserModel
from app.redis_depends import get_redis
from app.schemas import Order as OrderSchema
from app.schemas import OrderList, ProductFilters

router = APIRouter(
    prefix="/orders",
    tags=["orders"],
)


async def _load_order_with_items(db: AsyncSession, order_id: int) -> OrderModel | None:
    """
    Загрузка заказа с товарами.
    """
    result = await db.scalars(
        select(OrderModel)
        .options(
            selectinload(OrderModel.items).selectinload(OrderItemModel.product),
        )
        .where(OrderModel.id == order_id)
    )
    return result.first()


async def _invalidate_order_cache(
    redis_client, user_id: int, order_id: int | None = None
):
    """
    Инвалидирует кэш заказов пользователя.
    """
    if order_id:
        await redis_client.delete(f"cache:orders:user:{user_id}:detail:{order_id}")

    # Инвалидируем список заказов
    await redis_client.delete(f"cache:orders:user:{user_id}:list")


@router.get("/", response_model=OrderList)
async def list_orders(
    filters: ProductFilters = Depends(),
    db: AsyncSession = Depends(get_async_db),
    current_user: UserModel = Depends(get_current_buyer),
    redis_client=Depends(get_redis),
):
    """
    Возвращает список всех активных заказов (с кэшированием в Redis).
    Доступ: Только аутентифицированные пользователи с ролью 'buyer'.
    """
    page = filters.page
    page_size = min(filters.page_size, 100)  # orders capped at 100

    cache_key = (
        f"cache:orders:user:{current_user.id}:list:page={page}:page_size={page_size}"
    )

    cached = await get_cached(redis_client, cache_key)
    if cached:
        logger.info(
            f"Cache HIT for orders list: {cache_key} (cached since {cached['age']:.2f}s ago)"
        )
        return cached["data"]

    logger.info(f"Cache MISS for orders list: {cache_key}")

    """
    Возвращает заказы текущего пользователя с простой пагинацией (с кэшированием в Redis).
    Доступ: Только аутентифицированные пользователи с ролью 'buyer'.
    """
    total = await db.scalar(
        select(func.count(OrderModel.id)).where(OrderModel.user_id == current_user.id)
    )
    result = await db.scalars(
        select(OrderModel)
        .options(selectinload(OrderModel.items).selectinload(OrderItemModel.product))
        .where(OrderModel.user_id == current_user.id)
        .order_by(OrderModel.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    orders = result.all()

    response_data = {
        "items": orders,
        "total": total or 0,
        "page": page,
        "page_size": page_size,
    }

    # Кэшируем результат
    await set_cached(redis_client, cache_key, response_data, CACHE_TTL)

    return response_data


@router.get("/{order_id}", response_model=OrderSchema)
async def get_order(
    order_id: int,
    db: AsyncSession = Depends(get_async_db),
    current_user: UserModel = Depends(get_current_buyer),
    redis_client=Depends(get_redis),
):
    """
    Возвращает детальную информацию по заказу, если он принадлежит пользователю (с кэшированием в Redis).
    Доступ: Только аутентифицированные пользователи с ролью 'buyer'.
    """
    cache_key = f"cache:orders:user:{current_user.id}:detail:{order_id}"

    cached = await get_cached(redis_client, cache_key)
    if cached:
        logger.info(
            f"Cache HIT for order detail: {cache_key} (cached since {cached['age']:.2f}s ago)"
        )
        return cached["data"]

    logger.info(f"Cache MISS for order detail: {cache_key}")

    order = await _load_order_with_items(db, order_id)
    if not order or order.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Order not found"
        )

    # Кэшируем результат
    await set_cached(redis_client, cache_key, order, CACHE_TTL)

    return order


@router.post(
    "/checkout", response_model=OrderSchema, status_code=status.HTTP_201_CREATED
)
async def checkout_order(
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_async_db),
    current_user: UserModel = Depends(get_current_buyer),
    redis_client=Depends(get_redis),
):
    """
    Создаёт заказ на основе текущей корзины пользователя.
    Сохраняет позиции заказа, вычитает остатки и очищает корзину.
    После оформления в фоне отправляется письмо с подтверждением заказа.
    Доступ: Только аутентифицированные пользователи с ролью 'buyer'.
    """
    try:
        cart_result = await db.scalars(
            select(CartItemModel)
            .options(selectinload(CartItemModel.product))
            .where(CartItemModel.user_id == current_user.id)
            .order_by(CartItemModel.id)
        )
        cart_items = cart_result.all()
        if not cart_items:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Cart is empty"
            )

        order = OrderModel(user_id=current_user.id, status="pending", items=[])
        total_amount = Decimal("0.00")

        for cart_item in cart_items:
            product = cart_item.product
            if not product.is_active:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Product {cart_item.product_id} is unavailable",
                )
            if product.stock < cart_item.quantity:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Not enough stock for product {product.name}",
                )

            unit_price = Decimal(str(product.price))
            total_price = (unit_price * cart_item.quantity).quantize(Decimal("0.01"))
            total_amount = (total_amount + total_price).quantize(Decimal("0.01"))

            order_item = OrderItemModel(
                product_id=cart_item.product_id,
                quantity=cart_item.quantity,
                unit_price=unit_price,
                total_price=total_price,
            )
            order.items.append(order_item)

            old_stock = product.stock
            product.stock -= cart_item.quantity
            publish_stock_update(
                cart_item.product_id, old_stock, product.stock
            )

        order.total_amount = total_amount
        db.add(order)
        await db.flush()

        await db.execute(
            delete(CartItemModel).where(CartItemModel.user_id == current_user.id)
        )
        await db.commit()

        # Reload order with items and products after commit
        order = await _load_order_with_items(db, order.id)

        # Отправка письма с подтверждением заказа через Celery
        send_order_confirmation_email.delay(
            current_user.email,
            order.id,
            float(order.total_amount),
        )

        # Инвалидация кэша заказов и корзины
        await _invalidate_order_cache(redis_client, current_user.id, order_id=order.id)

        return order
    except HTTPException:
        raise
    except Exception as e:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error creating order: {e!s}",
        )


@router.delete("/{order_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_order(
    order_id: int,
    db: AsyncSession = Depends(get_async_db),
    current_user: UserModel = Depends(get_current_buyer),
    redis_client=Depends(get_redis),
):
    """
    Удаляет заказ и все его позиции, возвращая остатки товаров на склад.
    Доступ: Только аутентифицированные пользователи с ролью 'buyer'.
    """
    order = await _load_order_with_items(db, order_id)
    if not order or order.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Order not found"
        )

    for item in order.items:
        product = item.product
        old_stock = product.stock
        product.stock += item.quantity
        publish_stock_update(item.product_id, old_stock, product.stock)

    await db.delete(order)
    await db.commit()

    # Инвалидация кэша заказов
    await _invalidate_order_cache(redis_client, current_user.id, order_id=order_id)
