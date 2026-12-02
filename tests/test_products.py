"""
Тесты эндпоинтов товаров (products).
"""


class TestGetAllProducts:
    """GET /products/ - получение списка товаров."""

    async def test_get_products_empty(self, client, db_session):
        """Пустой список товаров."""
        response = await client.get("/products/")
        assert response.status_code == 200
        data = response.json()
        assert "items" in data
        assert data["items"] == []
        assert data["total"] == 0

    async def test_get_products_with_data(self, client, test_product, seller_user):
        """Список товаров содержит созданный товар."""
        response = await client.get("/products/")
        data = response.json()
        assert data["total"] >= 1
        assert len(data["items"]) >= 1

    async def test_get_products_pagination(self, client, test_product, test_product2, seller_user):
        """Проверка пагинации."""
        response = await client.get("/products/?page_size=1")
        data = response.json()
        assert data["page"] == 1
        assert data["page_size"] == 1
        assert len(data["items"]) <= 1

    async def test_get_products_filter_by_category(self, client, test_product, test_category, seller_user):
        """Фильтрация по категории."""
        response = await client.get(f"/products/?category_id={test_category.id}")
        data = response.json()
        for item in data["items"]:
            assert item["category_id"] == test_category.id

    async def test_get_products_search(self, client, test_product, seller_user):
        """Поиск по названию."""
        response = await client.get("/products/?search=laptop")
        data = response.json()
        names = [item["name"].lower() for item in data["items"]]
        assert "laptop" in names

    async def test_get_products_no_search_result(self, client, test_product, seller_user):
        """Поиск без результатов."""
        response = await client.get("/products/?search=nonexistentproductxyz")
        data = response.json()
        assert data["total"] == 0
        assert data["items"] == []

    async def test_get_products_filter_price_range(self, client, test_product, test_product2, seller_user):
        """Фильтрация по диапазону цен."""
        response = await client.get("/products/?min_price=50&max_price=1000")
        data = response.json()
        for item in data["items"]:
            assert item["price"] >= 50
            assert item["price"] <= 1000

    async def test_get_products_in_stock(self, client, test_product, seller_user):
        """Фильтрация по наличию на складе."""
        response = await client.get("/products/?in_stock=true")
        data = response.json()
        for item in data["items"]:
            assert item["stock"] > 0

    async def test_get_products_response_fields(self, client, test_product, seller_user):
        """Проверка полей в ответе."""
        response = await client.get("/products/")
        data = response.json()
        product = data["items"][0]
        assert "id" in product
        assert "name" in product
        assert "price" in product
        assert "stock" in product
        assert "category_id" in product
        assert "is_active" in product


class TestCreateProduct:
    """POST /products/ - создание товара."""

    async def test_create_product_success(self, client, test_category, seller_user):
        """Успешное создание товара продавцом."""
        response = await client.post(
            "/products/",
            data={
                "name": "Keyboard",
                "price": "79.99",
                "stock": "25",
                "category_id": str(test_category.id),
            },
            headers=auth_header(seller_user["token"]),
        )
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Keyboard"
        assert data["price"] == 79.99
        assert data["stock"] == 25
        assert "id" in data

    async def test_create_product_unauthorized(self, client, test_category, buyer_user):
        """Создание товара не-продавцом."""
        response = await client.post(
            "/products/",
            data={
                "name": "Keyboard",
                "price": "79.99",
                "stock": "25",
                "category_id": str(test_category.id),
            },
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 403

    async def test_create_product_no_auth(self, client, test_category):
        """Создание товара без авторизации."""
        response = await client.post(
            "/products/",
            data={
                "name": "Keyboard",
                "price": "79.99",
                "stock": "25",
                "category_id": str(test_category.id),
            },
        )
        assert response.status_code == 401

    async def test_create_product_invalid_price(self, client, test_category, seller_user):
        """Создание товара с некорректной ценой."""
        response = await client.post(
            "/products/",
            data={
                "name": "Keyboard",
                "price": "-10",
                "stock": "25",
                "category_id": str(test_category.id),
            },
            headers=auth_header(seller_user["token"]),
        )
        assert response.status_code == 422

    async def test_create_product_invalid_stock(self, client, test_category, seller_user):
        """Создание товара с отрицательным количеством."""
        response = await client.post(
            "/products/",
            data={
                "name": "Keyboard",
                "price": "79.99",
                "stock": "-5",
                "category_id": str(test_category.id),
            },
            headers=auth_header(seller_user["token"]),
        )
        assert response.status_code == 422

    async def test_create_product_name_validation(self, client, test_category, seller_user):
        """Валидация названия товара."""
        response = await client.post(
            "/products/",
            data={
                "name": "AB",
                "price": "79.99",
                "stock": "25",
                "category_id": str(test_category.id),
            },
            headers=auth_header(seller_user["token"]),
        )
        assert response.status_code == 422


class TestGetProductById:
    """GET /products/{product_id} - получение товара по ID."""

    async def test_get_product_success(self, client, test_product, seller_user):
        """Успешное получение товара."""
        response = await client.get(f"/products/{test_product.id}")
        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Laptop"
        assert data["price"] == 999.99

    async def test_get_product_not_found(self, client):
        """Получение несуществующего товара."""
        response = await client.get("/products/99999")
        assert response.status_code == 404

class TestGetProductsByCategory:
    """GET /products/category/{category_id} - товары по категории."""

    async def test_get_by_category_success(self, client, test_product, test_category, seller_user):
        """Получение товаров по категории."""
        response = await client.get(f"/products/category/{test_category.id}")
        assert response.status_code == 200
        data = response.json()
        assert len(data) >= 1

    async def test_get_by_category_not_found(self, client):
        """Получение товаров по несуществующей категории."""
        response = await client.get("/products/category/99999")
        assert response.status_code == 404


class TestUpdateProduct:
    """PUT /products/{product_id} - обновление товара."""

    async def test_update_product_success(self, client, test_product, seller_user):
        """Успешное обновление товара."""
        response = await client.put(
            f"/products/{test_product.id}",
            data={
                "name": "Updated Laptop",
                "price": "1099.99",
                "stock": "15",
                "category_id": str(test_product.category_id),
            },
            headers=auth_header(seller_user["token"]),
        )
        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Updated Laptop"
        assert data["price"] == 1099.99

    async def test_update_product_not_found(self, client, seller_user):
        """Обновление несуществующего товара."""
        response = await client.put(
            "/products/99999",
            data={
                "name": "Ghost",
                "price": "100",
                "stock": "10",
                "category_id": "1",
            },
            headers=auth_header(seller_user["token"]),
        )
        assert response.status_code == 404

    async def test_update_product_own_only(self, client, test_product, buyer_user):
        """Обновление чужого товара."""
        response = await client.put(
            f"/products/{test_product.id}",
            data={
                "name": "Hacked",
                "price": "1",
                "stock": "999",
                "category_id": str(test_product.category_id),
            },
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 403

    async def test_update_product_no_auth(self, client, test_product):
        """Обновление товара без авторизации."""
        response = await client.put(
            f"/products/{test_product.id}",
            data={
                "name": "Hacked",
                "price": "1",
                "stock": "999",
                "category_id": str(test_product.category_id),
            },
        )
        assert response.status_code == 401


class TestDeleteProduct:
    """DELETE /products/{product_id} - удаление товара."""

    async def test_delete_product_success(self, client, test_product, seller_user):
        """Успешное удаление товара."""
        response = await client.delete(
            f"/products/{test_product.id}",
            headers=auth_header(seller_user["token"]),
        )
        assert response.status_code == 200
        data = response.json()
        assert data["is_active"] is False

    async def test_delete_product_not_found(self, client, seller_user):
        """Удаление несуществующего товара."""
        response = await client.delete(
            "/products/99999",
            headers=auth_header(seller_user["token"]),
        )
        assert response.status_code == 404

    async def test_delete_product_own_only(self, client, test_product, buyer_user):
        """Удаление чужого товара."""
        response = await client.delete(
            f"/products/{test_product.id}",
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 403

    async def test_delete_product_removes_from_list(self, client, test_product, seller_user):
        """Удалённый товар исчезает из списка."""
        product_id = test_product.id
        await client.delete(f"/products/{product_id}", headers=auth_header(seller_user["token"]))

        response = await client.get("/products/")
        data = response.json()
        ids = [p["id"] for p in data["items"]]
        assert product_id not in ids

    async def test_delete_product_twice(self, client, test_product, seller_user):
        """Повторное удаление товара."""
        product_id = test_product.id
        await client.delete(f"/products/{product_id}", headers=auth_header(seller_user["token"]))
        response = await client.delete(f"/products/{product_id}", headers=auth_header(seller_user["token"]))
        assert response.status_code == 404


def auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}
