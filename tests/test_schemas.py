"""
Тесты валидации Pydantic-моделей (schemas).
"""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas import (
    CartItemCreate,
    CartItemUpdate,
    CategoryCreate,
    ProductCreate,
    ProductFilters,
    RefreshTokenRequest,
    ReviewCreate,
    UserCreate,
)

# ---------------------------------------------------------------------------
# CategoryCreate
# ---------------------------------------------------------------------------

class TestCategoryCreate:
    def test_valid_category(self):
        category = CategoryCreate(name="Electronics")
        assert category.name == "Electronics"

    def test_name_too_short(self):
        with pytest.raises(ValidationError) as exc_info:
            CategoryCreate(name="AB")
        assert "name" in str(exc_info.value)

    def test_name_too_long(self):
        with pytest.raises(ValidationError) as exc_info:
            CategoryCreate(name="A" * 51)
        assert "name" in str(exc_info.value)

    def test_name_with_leading_spaces(self):
        """Пробелы в начале автоматически удаляются (strip)."""
        category = CategoryCreate(name=" Electronics")
        assert category.name == "Electronics"

    def test_name_with_trailing_spaces(self):
        """Пробелы в конце автоматически удаляются (strip)."""
        category = CategoryCreate(name="Electronics ")
        assert category.name == "Electronics"

    def test_name_min_length_boundary(self):
        """Граничное условие: ровно 3 символа — должно пройти."""
        category = CategoryCreate(name="ABC")
        assert category.name == "ABC"


# ---------------------------------------------------------------------------
# ProductCreate
# ---------------------------------------------------------------------------

class TestProductCreate:
    def test_valid_product(self):
        product = ProductCreate(
            name="Laptop",
            price=Decimal("999.99"),
            stock=10,
            category_id=1,
        )
        assert product.name == "Laptop"
        assert product.price == Decimal("999.99")
        assert product.stock == 10

    def test_valid_product_with_description(self):
        product = ProductCreate(
            name="Laptop",
            price=Decimal("999.99"),
            stock=10,
            category_id=1,
            description="A great laptop",
        )
        assert product.description == "A great laptop"

    def test_price_zero(self):
        with pytest.raises(ValidationError) as exc_info:
            ProductCreate(name="Laptop", price=Decimal(0), stock=10, category_id=1)
        assert "price" in str(exc_info.value)

    def test_price_negative(self):
        with pytest.raises(ValidationError) as exc_info:
            ProductCreate(name="Laptop", price=Decimal(-10), stock=10, category_id=1)
        assert "price" in str(exc_info.value)

    def test_stock_negative(self):
        with pytest.raises(ValidationError) as exc_info:
            ProductCreate(name="Laptop", price=Decimal(100), stock=-1, category_id=1)
        assert "stock" in str(exc_info.value)

    def test_stock_zero(self):
        """Граничное условие: stock=0 допустимо."""
        product = ProductCreate(name="Laptop", price=Decimal(100), stock=0, category_id=1)
        assert product.stock == 0

    def test_name_too_short(self):
        with pytest.raises(ValidationError) as exc_info:
            ProductCreate(name="AB", price=Decimal(100), stock=10, category_id=1)
        assert "name" in str(exc_info.value)

    def test_name_with_spaces(self):
        """Пробелы в начале/конце автоматически удаляются (strip)."""
        product = ProductCreate(name=" Laptop", price=Decimal(100), stock=10, category_id=1)
        assert product.name == "Laptop"

    def test_price_rounding(self):
        """Проверка округления цены до 2 знаков."""
        product = ProductCreate(name="Laptop", price=Decimal("999.999"), stock=10, category_id=1)
        assert product.price == Decimal("1000.00")

    def test_description_too_long(self):
        with pytest.raises(ValidationError) as exc_info:
            ProductCreate(name="Laptop", price=100, stock=10, category_id=1, description="A" * 501)
        assert "description" in str(exc_info.value)


# ---------------------------------------------------------------------------
# UserCreate
# ---------------------------------------------------------------------------

class TestUserCreate:
    def test_valid_user(self):
        user = UserCreate(email="test@example.com", password="12345678", role="buyer")
        assert user.email == "test@example.com"
        assert user.role == "buyer"

    def test_email_lowercase(self):
        user = UserCreate(email="TEST@EXAMPLE.COM", password="12345678", role="buyer")
        assert user.email == "test@example.com"

    def test_password_too_short(self):
        with pytest.raises(ValidationError) as exc_info:
            UserCreate(email="test@example.com", password="1234567", role="buyer")
        assert "password" in str(exc_info.value)

    def test_password_non_digit(self):
        with pytest.raises(ValidationError) as exc_info:
            UserCreate(email="test@example.com", password="abcdefgh", role="buyer")
        assert "password" in str(exc_info.value)

    def test_invalid_role(self):
        with pytest.raises(ValidationError) as exc_info:
            UserCreate(email="test@example.com", password="12345678", role="superadmin")
        assert "role" in str(exc_info.value)

    def test_valid_roles(self):
        """Проверка всех допустимых ролей."""
        for role in ["buyer", "seller", "admin"]:
            user = UserCreate(email="test@example.com", password="12345678", role=role)
            assert user.role == role


# ---------------------------------------------------------------------------
# ReviewCreate
# ---------------------------------------------------------------------------

class TestReviewCreate:
    def test_valid_review(self):
        review = ReviewCreate(product_id=1, grade=5, comment="Great!")
        assert review.product_id == 1
        assert review.grade == 5

    def test_review_without_comment(self):
        review = ReviewCreate(product_id=1, grade=4)
        assert review.comment is None

    def test_grade_too_low(self):
        with pytest.raises(ValidationError) as exc_info:
            ReviewCreate(product_id=1, grade=0)
        assert "grade" in str(exc_info.value)

    def test_grade_too_high(self):
        with pytest.raises(ValidationError) as exc_info:
            ReviewCreate(product_id=1, grade=6)
        assert "grade" in str(exc_info.value)

    def test_grade_boundary_min(self):
        """Граничное условие: grade=1 допустимо."""
        review = ReviewCreate(product_id=1, grade=1)
        assert review.grade == 1

    def test_grade_boundary_max(self):
        """Граничное условие: grade=5 допустимо."""
        review = ReviewCreate(product_id=1, grade=5)
        assert review.grade == 5

    def test_comment_too_long(self):
        with pytest.raises(ValidationError) as exc_info:
            ReviewCreate(product_id=1, grade=5, comment="A" * 501)
        assert "comment" in str(exc_info.value)


# ---------------------------------------------------------------------------
# CartItemCreate / CartItemUpdate
# ---------------------------------------------------------------------------

class TestCartItem:
    def test_valid_cart_item_create(self):
        item = CartItemCreate(product_id=1, quantity=2)
        assert item.product_id == 1
        assert item.quantity == 2

    def test_quantity_zero(self):
        with pytest.raises(ValidationError) as exc_info:
            CartItemCreate(product_id=1, quantity=0)
        assert "quantity" in str(exc_info.value)

    def test_quantity_negative(self):
        with pytest.raises(ValidationError) as exc_info:
            CartItemCreate(product_id=1, quantity=-1)
        assert "quantity" in str(exc_info.value)

    def test_valid_cart_item_update(self):
        update = CartItemUpdate(quantity=5)
        assert update.quantity == 5

    def test_update_quantity_zero(self):
        with pytest.raises(ValidationError) as exc_info:
            CartItemUpdate(quantity=0)
        assert "quantity" in str(exc_info.value)


# ---------------------------------------------------------------------------
# RefreshTokenRequest
# ---------------------------------------------------------------------------

class TestRefreshTokenRequest:
    def test_valid_refresh_token(self):
        token = "a" * 20
        request = RefreshTokenRequest(refresh_token=token)
        assert request.refresh_token == token

    def test_token_too_short(self):
        with pytest.raises(ValidationError) as exc_info:
            RefreshTokenRequest(refresh_token="short")
        assert "refresh_token" in str(exc_info.value)


# ---------------------------------------------------------------------------
# ProductFilters
# ---------------------------------------------------------------------------

class TestProductFilters:
    def test_default_filters(self):
        filters = ProductFilters()
        assert filters.page == 1
        assert filters.page_size == 20

    def test_custom_filters(self):
        filters = ProductFilters(page=2, page_size=10, category_id=5)
        assert filters.page == 2
        assert filters.page_size == 10
        assert filters.category_id == 5

    def test_min_price_greater_than_max(self):
        with pytest.raises(ValidationError) as exc_info:
            ProductFilters(min_price=100, max_price=50)
        assert "Value error" in str(exc_info.value) or "min_price" in str(exc_info.value)

    def test_search_with_only_spaces(self):
        with pytest.raises(ValidationError) as exc_info:
            ProductFilters(search="   ")
        assert "search" in str(exc_info.value) or "Value error" in str(exc_info.value)

    def test_page_size_max(self):
        """Граничное условие: page_size=100 допустимо."""
        filters = ProductFilters(page_size=100)
        assert filters.page_size == 100

    def test_page_size_over_max(self):
        with pytest.raises(ValidationError) as exc_info:
            ProductFilters(page_size=101)
        assert "page_size" in str(exc_info.value)

    def test_page_zero(self):
        with pytest.raises(ValidationError) as exc_info:
            ProductFilters(page=0)
        assert "page" in str(exc_info.value)
