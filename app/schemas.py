from datetime import datetime
from decimal import Decimal
from typing import Annotated, Optional

from fastapi import Query

from fastapi import Form
from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

# ---------------------------------------------------------------------------
# Утилиты
# ---------------------------------------------------------------------------


def _validate_password_strength(password: str) -> str:
    """Проверяет, что пароль содержит только цифры и минимум 8 символов."""
    if len(password) < 8:
        raise ValueError("Пароль должен содержать минимум 8 символов")
    if not password.isdigit():
        raise ValueError("Пароль должен содержать только цифры")
    return password


def _validate_name_field(value: str, field_name: str = "name") -> str:
    """Нормализует и валидирует поля с названиями."""
    stripped = value.strip()
    if len(stripped) < 3:
        raise ValueError(f"{field_name} должен содержать минимум 3 символа")
    if len(stripped) > 100:
        raise ValueError(f"{field_name} не должен превышать 100 символов")
    if stripped != value:
        raise ValueError(
            f"{field_name} не должен содержать пробелы в начале или в конце"
        )
    return stripped


def _validate_comment(value: str | None) -> str | None:
    """Нормализует текстовое поле-комментарий."""
    if value is None:
        return None
    stripped = value.strip()
    if len(stripped) > 500:
        raise ValueError("Комментарий не должен превышать 500 символов")
    return stripped


# ---------------------------------------------------------------------------
# Категории
# ---------------------------------------------------------------------------


class CategoryCreate(BaseModel):
    """
    Модель для создания и обновления категории.
    Используется в POST и PUT запросах.
    """

    name: str = Field(
        ...,
        min_length=3,
        max_length=50,
        description="Название категории (3-50 символов)",
    )

    @field_validator("name")
    @classmethod
    def name_not_padded(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 3:
            raise ValueError("Название категории должно содержать минимум 3 символа")
        return v


class Category(BaseModel):
    """
    Модель для ответа с данными категории.
    Используется в GET-запросах.
    """

    id: int = Field(..., description="Уникальный идентификатор категории")
    name: str = Field(..., description="Название категории")
    is_active: bool = Field(..., description="Активность категории")

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Товары
# ---------------------------------------------------------------------------


class ProductCreate(BaseModel):
    """
    Модель для создания и обновления товара.
    Используется в POST и PUT запросах.
    """

    name: str = Field(
        ...,
        min_length=3,
        max_length=100,
        description="Название товара (3-100 символов)",
    )
    description: str | None = Field(
        None,
        max_length=500,
        description="Описание товара (до 500 символов)",
    )
    price: Decimal = Field(
        ...,
        gt=0,
        description="Цена товара (больше 0)",
    )
    stock: int = Field(
        ...,
        ge=0,
        description="Количество товара на складе (0 или больше)",
    )
    category_id: int = Field(
        ...,
        gt=0,
        description="ID категории, к которой относится товар",
    )

    @field_validator("name")
    @classmethod
    def name_not_padded(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 3:
            raise ValueError("Название товара должно содержать минимум 3 символа")
        return v

    @field_validator("description")
    @classmethod
    def description_not_padded(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        if len(v) > 500:
            raise ValueError("Описание не должно превышать 500 символов")
        return v

    @field_validator("price")
    @classmethod
    def price_positive(cls, v: Decimal) -> Decimal:
        if v <= 0:
            raise ValueError("Цена должна быть больше нуля")
        # Округляем до 2 знаков после запятой для корректной работы с валютой
        return v.quantize(Decimal("0.01"))

    @classmethod
    def as_form(
        cls,
        name: Annotated[str, Form(...)],
        price: Annotated[Decimal, Form(...)],
        stock: Annotated[int, Form(...)],
        category_id: Annotated[int, Form(...)],
        description: Annotated[str | None, Form()] = None,
    ) -> "ProductCreate":
        return cls(
            name=name,
            description=description,
            price=price,
            stock=stock,
            category_id=category_id,
        )


class Product(BaseModel):
    """
    Модель для ответа с данными товара.
    Используется в GET-запросах.
    """

    id: int = Field(..., description="Уникальный идентификатор товара")
    name: str = Field(..., description="Название товара")
    description: str | None = Field(None, description="Описание товара")
    price: Decimal = Field(..., gt=0, description="Цена товара в рублях")
    image_url: str | None = Field(None, description="URL изображения товара")
    stock: int = Field(..., description="Количество товара на складе")
    category_id: int = Field(..., description="ID категории")
    is_active: bool = Field(..., description="Активность товара")

    model_config = ConfigDict(from_attributes=True)

    @field_serializer("price")
    def serialize_price(self, value: Decimal, _info) -> float:
        """Сериализует price как float вместо строки."""
        return float(value)


class ProductList(BaseModel):
    """
    Список пагинации для товаров.
    """

    items: list[Product] = Field(description="Товары для текущей страницы")
    total: int = Field(ge=0, description="Общее количество товаров")
    page: int = Field(ge=1, description="Номер текущей страницы")
    page_size: int = Field(ge=1, description="Количество элементов на странице")


# ---------------------------------------------------------------------------
# Пользователи
# ---------------------------------------------------------------------------


class UserCreate(BaseModel):
    email: EmailStr = Field(description="Email пользователя")
    password: str = Field(min_length=8, description="Пароль (минимум 8 символов)")
    role: str = Field(
        default="buyer",
        pattern="^(buyer|seller|admin)$",
        description="Роль: 'buyer', 'seller' или 'admin'",
    )

    @field_validator("email")
    @classmethod
    def email_lower(cls, v: str) -> str:
        return v.strip().lower()

    @field_validator("password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        return _validate_password_strength(v)

    @field_validator("role")
    @classmethod
    def role_normalized(cls, v: str) -> str:
        return v.strip().lower()


class User(BaseModel):
    id: int
    email: EmailStr
    is_active: bool
    role: str
    model_config = ConfigDict(from_attributes=True)


class RefreshTokenRequest(BaseModel):
    refresh_token: str = Field(..., min_length=10, description="Refresh token")


# ---------------------------------------------------------------------------
# Отзывы
# ---------------------------------------------------------------------------


class ReviewCreate(BaseModel):
    """
    Модель для создания отзыва.
    Используется в POST запросах.
    """

    product_id: int = Field(
        ..., gt=0, description="ID товара, к которому относится отзыв"
    )
    comment: str | None = Field(None, description="Текст отзыва (необязательное поле)")
    grade: int = Field(..., ge=1, le=5, description="Оценка товара от 1 до 5")

    @field_validator("comment")
    @classmethod
    def comment_not_padded(cls, v: str | None) -> str | None:
        return _validate_comment(v)


class Review(BaseModel):
    """
    Модель для ответа с данными отзыва.
    Используется в GET запросах.
    """

    id: int = Field(..., description="Уникальный идентификатор отзыва")
    user_id: int = Field(..., description="ID пользователя, оставившего отзыв")
    product_id: int = Field(..., description="ID товара")
    comment: str | None = Field(None, description="Текст отзыва")
    comment_date: datetime = Field(..., description="Дата и время создания отзыва")
    grade: int = Field(..., description="Оценка товара (1-5)")
    is_active: bool = Field(..., description="Активность отзыва")

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Корзина
# ---------------------------------------------------------------------------


class CartItemBase(BaseModel):
    product_id: int = Field(gt=0, description="ID товара")
    quantity: int = Field(ge=1, description="Количество товара")


class CartItemCreate(CartItemBase):
    """Модель для добавления нового товара в корзину."""


class CartItemUpdate(BaseModel):
    """Модель для обновления количества товара в корзине."""

    quantity: int = Field(..., ge=1, description="Новое количество товара")


class CartItem(BaseModel):
    """Товар в корзине с данными продукта."""

    id: int = Field(..., description="ID позиции корзины")
    quantity: int = Field(..., ge=1, description="Количество товара")
    product: Product = Field(..., description="Информация о товаре")

    model_config = ConfigDict(from_attributes=True)


class Cart(BaseModel):
    """Полная информация о корзине пользователя."""

    user_id: int = Field(..., description="ID пользователя")
    items: list[CartItem] = Field(
        default_factory=list, description="Содержимое корзины"
    )
    total_quantity: int = Field(..., ge=0, description="Общее количество товаров")
    total_price: float = Field(..., ge=0, description="Общая стоимость товаров")

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Заказы
# ---------------------------------------------------------------------------


class OrderItem(BaseModel):
    id: int = Field(..., description="ID позиции заказа")
    product_id: int = Field(..., description="ID товара")
    quantity: int = Field(..., ge=1, description="Количество")
    unit_price: Decimal = Field(
        ..., ge=0, description="Цена за единицу на момент покупки"
    )
    total_price: Decimal = Field(..., ge=0, description="Сумма по позиции")
    product: Product | None = Field(None, description="Полная информация о товаре")

    model_config = ConfigDict(from_attributes=True)

    @field_serializer("unit_price", "total_price")
    def serialize_decimal_fields(self, value: Decimal, _info) -> float:
        """Сериализует Decimal поля как float вместо строки."""
        return float(value)


class Order(BaseModel):
    id: int = Field(..., description="ID заказа")
    user_id: int = Field(..., description="ID пользователя")
    status: str = Field(..., description="Текущий статус заказа")
    total_amount: Decimal = Field(..., ge=0, description="Общая стоимость")
    created_at: datetime = Field(..., description="Когда заказ был создан")
    updated_at: datetime | None = Field(
        None, description="Когда последний раз обновлялся"
    )
    items: list[OrderItem] = Field(default_factory=list, description="Список позиций")

    model_config = ConfigDict(from_attributes=True)

    @field_serializer("total_amount")
    def serialize_total_amount(self, value: Decimal, _info) -> float:
        """Сериализует total_amount как float вместо строки."""
        return float(value)


class OrderList(BaseModel):
    items: list[Order] = Field(..., description="Заказы на текущей странице")
    total: int = Field(ge=0, description="Общее количество заказов")
    page: int = Field(ge=1, description="Текущая страница")
    page_size: int = Field(ge=1, description="Размер страницы")

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Query-параметры для фильтрации товаров (Pydantic-модели)
# ---------------------------------------------------------------------------


class ProductFilters(BaseModel):
    """
    Pydantic-модель для валидации query-параметров фильтрации товаров.
    """

    page: int = Field(1, ge=1, description="Номер страницы")
    page_size: int = Field(20, ge=1, le=100, description="Элементов на странице")
    category_id: int | None = Field(None, gt=0, description="ID категории")
    search: str | None = Field(None, description="Поиск по названию")
    min_price: Decimal | None = Field(None, ge=0, description="Минимальная цена")
    max_price: Decimal | None = Field(None, ge=0, description="Максимальная цена")
    in_stock: bool | None = Field(
        None, description="true — только в наличии, false — только без остатка"
    )
    seller_id: int | None = Field(None, gt=0, description="ID продавца")

    @model_validator(mode="after")
    def check_price_range(self) -> "ProductFilters":
        if (
            self.min_price is not None
            and self.max_price is not None
            and self.min_price > self.max_price
        ):
            raise ValueError("min_price не может быть больше max_price")
        return self

    @field_validator("search", mode="after")
    @classmethod
    def search_stripped(cls, v: str | None) -> str | None:
        if v is not None:
            v = v.strip()
            if not v:
                raise ValueError("Поиск не может состоять только из пробелов")
        return v