from decimal import Decimal
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from loguru import logger
from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_seller
from app.cache import get_cached, set_cached
from app.config import CACHE_TTL
from app.db_depends import get_async_db
from app.stock_sync import publish_stock_update
from app.models.categories import Category as CategoryModel
from app.models.products import Product as ProductModel
from app.models.users import User as UserModel
from app.redis_depends import get_redis
from app.schemas import (
    Product as ProductSchema,
)
from app.schemas import (
    ProductCreate,
    ProductFilters,
    ProductList,
)

# Создаём маршрутизатор для товаров
router = APIRouter(
    prefix="/products",
    tags=["products"],
)


BASE_DIR = Path(__file__).resolve().parent.parent.parent
MEDIA_ROOT = BASE_DIR / "media" / "products"
MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_IMAGE_SIZE = 2 * 1024 * 1024  # 2 097 152 байт


async def save_product_image(file: UploadFile) -> str:
    """
    Сохраняет изображение товара и возвращает относительный URL.
    """
    if file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Only JPG, PNG or WebP images are allowed"
        )

    content = await file.read()
    if len(content) > MAX_IMAGE_SIZE:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Image is too large")

    extension = Path(file.filename or "").suffix.lower() or ".jpg"
    file_name = f"{uuid.uuid4()}{extension}"
    file_path = MEDIA_ROOT / file_name
    file_path.write_bytes(content)

    return f"/media/products/{file_name}"


def remove_product_image(url: str | None) -> None:
    """
    Удаляет файл изображения, если он существует.
    """
    if not url:
        return
    relative_path = url.lstrip("/")
    file_path = BASE_DIR / relative_path
    if file_path.exists():
        file_path.unlink()


async def _invalidate_product_cache(
    redis_client, product_id: int | None = None, category_id: int | None = None
):
    """
    Инвалидирует кэш продуктов.
    """
    if product_id:
        await redis_client.delete(f"cache:products:detail:{product_id}")

    if category_id:
        await redis_client.delete(f"cache:products:category:{category_id}")

    # Инвалидируем общий список продуктов
    cursor = 0
    while True:
        cursor, keys = await redis_client.scan(
            cursor=cursor, match="cache:products:page=*", count=100
        )
        if keys:
            await redis_client.delete(*keys)
        if cursor == 0:
            break


@router.get("/", response_model=ProductList)
async def get_all_products(
    filters: ProductFilters = Depends(),
    db: AsyncSession = Depends(get_async_db),
    redis_client=Depends(get_redis),
):
    """
    Возвращает список всех активных товаров с поддержкой фильтров и поиска (с кэшированием в Redis).
    """
    page = filters.page
    page_size = filters.page_size
    category_id = filters.category_id
    search = filters.search
    min_price = filters.min_price
    max_price = filters.max_price
    in_stock = filters.in_stock
    seller_id = filters.seller_id

    # Формируем ключ кэша на основе параметров фильтрации
    cache_key = f"cache:products:page={page}:page_size={page_size}:category={category_id}:search={search}:min_price={min_price}:max_price={max_price}:in_stock={in_stock}:seller={seller_id}"

    cached = await get_cached(redis_client, cache_key)
    if cached:
        logger.info(
            f"Cache HIT for products list: {cache_key} (cached since {cached['age']:.2f}s ago)"
        )
        return cached["data"]

    logger.info(f"Cache MISS for products list: {cache_key}")

    filter_conditions = [ProductModel.is_active == True]

    if category_id is not None:
        filter_conditions.append(ProductModel.category_id == category_id)
    if search is not None:
        search_value = search.strip()
        if search_value:
            filter_conditions.append(
                func.lower(ProductModel.name).like(f"%{search_value.lower()}%")
            )
    if min_price is not None:
        filter_conditions.append(ProductModel.price >= min_price)
    if max_price is not None:
        filter_conditions.append(ProductModel.price <= max_price)
    if in_stock is not None:
        filter_conditions.append(
            ProductModel.stock > 0 if in_stock else ProductModel.stock == 0
        )
    if seller_id is not None:
        filter_conditions.append(ProductModel.seller_id == seller_id)

    total_stmt = (
        select(func.count()).select_from(ProductModel).where(*filter_conditions)
    )
    total = await db.scalar(total_stmt) or 0

    products_stmt = (
        select(ProductModel)
        .where(*filter_conditions)
        .order_by(ProductModel.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = (await db.scalars(products_stmt)).all()

    result = {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
    }

    # Кэшируем результат
    await set_cached(redis_client, cache_key, result, CACHE_TTL)

    return result


@router.post("/", response_model=ProductSchema, status_code=status.HTTP_201_CREATED)
async def create_product(
    name: Annotated[str, Form(...)],
    price: Annotated[Decimal, Form(...)],
    stock: Annotated[int, Form(...)],
    category_id: Annotated[int, Form(...)],
    description: Annotated[str | None, Form()] = None,
    image: UploadFile | None = File(None),
    db: AsyncSession = Depends(get_async_db),
    current_user: UserModel = Depends(get_current_seller),
    redis_client=Depends(get_redis),
):
    """
    Создаёт новый товар, привязанный к текущему продавцу (только для 'seller').
    """
    try:
        product = ProductCreate(
            name=name,
            price=price,
            stock=stock,
            category_id=category_id,
            description=description,
        )
        logger.info(f"Creating product: {product.name} for seller: {current_user.id}")
        result = await db.execute(
            select(CategoryModel).where(
                CategoryModel.id == product.category_id, CategoryModel.is_active == True
            )
        )
        category = result.first()
        if not category:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Category not found or inactive",
            )
        # Сохранение изображения (если есть)
        image_url = await save_product_image(image) if image else None
        # Создание товара
        db_product = ProductModel(
            **product.model_dump(), seller_id=current_user.id, image_url=image_url
        )
        db.add(db_product)
        await db.commit()
        await db.refresh(db_product)
        logger.info(f"Product created successfully: {db_product.id}")

        # Инвалидация кэша продуктов
        await _invalidate_product_cache(redis_client)

        return db_product
    except ValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e),
        )
    except HTTPException:
        raise
    except Exception as e:
        await db.rollback()
        logger.error(f"Error creating product: {e!s}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )


@router.get("/category/{category_id}", response_model=list[ProductSchema])
async def get_products_by_category(
    category_id: int,
    db: AsyncSession = Depends(get_async_db),
    redis_client=Depends(get_redis),
):
    """
    Возвращает список активных товаров в указанной категории по её ID (с кэшированием в Redis).
    """
    cache_key = f"cache:products:category:{category_id}"

    cached = await get_cached(redis_client, cache_key)
    if cached:
        logger.info(
            f"Cache HIT for products by category: {cache_key} (cached since {cached['age']:.2f}s ago)"
        )
        return cached["data"]

    logger.info(f"Cache MISS for products by category: {cache_key}")

    # Проверяем, существует ли активная категория
    category_result = await db.execute(
        select(CategoryModel).where(
            CategoryModel.id == category_id, CategoryModel.is_active == True
        )
    )
    category = category_result.first()
    if not category:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Category not found or inactive",
        )

    # Получаем активные товары в категории
    products_result = await db.execute(
        select(ProductModel).where(
            ProductModel.category_id == category_id, ProductModel.is_active == True
        )
    )
    products = products_result.scalars().all()

    # Кэшируем результат
    await set_cached(redis_client, cache_key, products, CACHE_TTL)

    return products


@router.get("/{product_id}", response_model=ProductSchema)
async def get_product(
    product_id: int,
    db: AsyncSession = Depends(get_async_db),
    redis_client=Depends(get_redis),
):
    """
    Возвращает детальную информацию о товаре по его ID (с кэшированием в Redis).
    """
    cache_key = f"cache:products:detail:{product_id}"

    cached = await get_cached(redis_client, cache_key)
    if cached:
        logger.info(
            f"Cache HIT for product detail: {cache_key} (cached since {cached['age']:.2f}s ago)"
        )
        return cached["data"]

    logger.info(f"Cache MISS for product detail: {cache_key}")

    # Проверяем, существует ли активный товар
    product_result = await db.execute(
        select(ProductModel).where(
            ProductModel.id == product_id, ProductModel.is_active == True
        )
    )
    product = product_result.scalars().first()
    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found or inactive",
        )

    # Проверяем, существует ли активная категория
    category_result = await db.execute(
        select(CategoryModel).where(
            CategoryModel.id == product.category_id, CategoryModel.is_active == True
        )
    )
    if not category_result.first():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Category not found or inactive",
        )

    # Кэшируем результат
    await set_cached(redis_client, cache_key, product, CACHE_TTL)

    return product


@router.put("/{product_id}", response_model=ProductSchema)
async def update_product(
    product_id: int,
    name: Annotated[str, Form(...)],
    price: Annotated[Decimal, Form(...)],
    stock: Annotated[int, Form(...)],
    category_id: Annotated[int, Form(...)],
    description: Annotated[str | None, Form()] = None,
    image: UploadFile | None = File(None),
    db: AsyncSession = Depends(get_async_db),
    current_user: UserModel = Depends(get_current_seller),
    redis_client=Depends(get_redis),
):
    """
    Обновляет товар, если он принадлежит текущему продавцу (только для 'seller').
    """
    product = ProductCreate(
        name=name,
        price=price,
        stock=stock,
        category_id=category_id,
        description=description,
    )
    result = await db.execute(
        select(ProductModel).where(
            ProductModel.id == product_id, ProductModel.is_active == True
        )
    )
    db_product = result.scalars().first()
    if not db_product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Product not found"
        )
    if db_product.seller_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only update your own products",
        )
    category_result = await db.execute(
        select(CategoryModel).where(
            CategoryModel.id == product.category_id, CategoryModel.is_active == True
        )
    )
    if not category_result.first():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Category not found or inactive",
        )
    old_stock = db_product.stock
    await db.execute(
        update(ProductModel)
        .where(ProductModel.id == product_id)
        .values(**product.model_dump())
    )
    if image:
        remove_product_image(db_product.image_url)
        db_product.image_url = await save_product_image(image)
    await db.commit()
    await db.refresh(db_product)  # Для консистентности данных

    # Публикация события об изменении остатков
    if db_product.stock != old_stock:
        publish_stock_update(product_id, old_stock, db_product.stock)

    # Инвалидация кэша продуктов
    await _invalidate_product_cache(redis_client, product_id=product_id)

    return db_product


@router.delete("/{product_id}", response_model=ProductSchema)
async def delete_product(
    product_id: int,
    db: AsyncSession = Depends(get_async_db),
    current_user: UserModel = Depends(get_current_seller),
    redis_client=Depends(get_redis),
):
    """
    Выполняет мягкое удаление товара, если он принадлежит текущему продавцу (только для 'seller').
    """
    result = await db.execute(
        select(ProductModel).where(
            ProductModel.id == product_id, ProductModel.is_active == True
        )
    )
    product = result.scalars().first()
    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found or inactive",
        )
    if product.seller_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only delete your own products",
        )
    remove_product_image(product.image_url)
    await db.execute(
        update(ProductModel)
        .where(ProductModel.id == product_id)
        .values(is_active=False)
    )
    await db.commit()
    await db.refresh(product)  # Для возврата is_active = False

    # Инвалидация кэша продуктов
    await _invalidate_product_cache(redis_client, product_id=product_id)

    return product
