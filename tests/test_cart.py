"""
Тесты эндпоинтов корзины (cart).
"""



class TestGetCart:
    """GET /cart/ - получение корзины."""

    async def test_get_cart_empty(self, client, buyer_user):
        """Пустая корзина."""
        response = await client.get("/cart/", headers=auth_header(buyer_user["token"]))
        assert response.status_code == 200
        data = response.json()
        assert data["items"] == []
        assert data["total_quantity"] == 0
        assert data["total_price"] == 0

    async def test_get_cart_with_items(self, client, buyer_user, test_product):
        """Корзина с товарами."""
        await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 2},
            headers=auth_header(buyer_user["token"]),
        )
        response = await client.get("/cart/", headers=auth_header(buyer_user["token"]))
        data = response.json()
        assert len(data["items"]) >= 1
        assert data["total_quantity"] >= 1
        assert data["total_price"] > 0

    async def test_get_cart_unauthorized(self, client):
        """Получение корзины без авторизации."""
        response = await client.get("/cart/")
        assert response.status_code == 401

    async def test_get_cart_seller_cannot_access(self, client, seller_user):
        """Продавец не может получить корзину."""
        response = await client.get("/cart/", headers=auth_header(seller_user["token"]))
        assert response.status_code == 403


class TestAddToCart:
    """POST /cart/items - добавление товара в корзину."""

    async def test_add_item_success(self, client, buyer_user, test_product):
        """Успешное добавление товара."""
        response = await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 1},
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 201
        data = response.json()
        assert data["product"]["id"] == test_product.id
        assert data["quantity"] == 1

    async def test_add_item_increases_quantity(self, client, buyer_user, test_product):
        """Повторное добавление увеличивает количество."""
        await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 2},
            headers=auth_header(buyer_user["token"]),
        )
        response = await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 3},
            headers=auth_header(buyer_user["token"]),
        )
        data = response.json()
        assert data["quantity"] == 5

    async def test_add_item_nonexistent_product(self, client, buyer_user):
        """Добавление несуществующего товара."""
        response = await client.post(
            "/cart/items",
            json={"product_id": 99999, "quantity": 1},
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 404

    async def test_add_item_unauthorized(self, client, test_product):
        """Добавление без авторизации."""
        response = await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 1},
        )
        assert response.status_code == 401

    async def test_add_item_seller_cannot_add(self, client, test_product, seller_user):
        """Продавец не может добавить товар в корзину."""
        response = await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 1},
            headers=auth_header(seller_user["token"]),
        )
        assert response.status_code == 403

    async def test_add_item_quantity_validation(self, client, buyer_user, test_product):
        """Валидация количества при добавлении."""
        response = await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 0},
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 422

    async def test_add_multiple_products(self, client, buyer_user, test_product, test_product2):
        """Добавление разных товаров."""
        await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 1},
            headers=auth_header(buyer_user["token"]),
        )
        await client.post(
            "/cart/items",
            json={"product_id": test_product2.id, "quantity": 2},
            headers=auth_header(buyer_user["token"]),
        )
        response = await client.get("/cart/", headers=auth_header(buyer_user["token"]))
        data = response.json()
        assert len(data["items"]) == 2
        assert data["total_quantity"] == 3


class TestUpdateCartItem:
    """PUT /cart/items/{product_id} - обновление количества."""

    async def test_update_item_success(self, client, buyer_user, test_product):
        """Успешное обновление количества."""
        await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 1},
            headers=auth_header(buyer_user["token"]),
        )
        response = await client.put(
            f"/cart/items/{test_product.id}",
            json={"quantity": 5},
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 200
        data = response.json()
        assert data["quantity"] == 5

    async def test_update_item_not_in_cart(self, client, buyer_user, test_product):
        """Обновление товара, которого нет в корзине."""
        response = await client.put(
            f"/cart/items/{test_product.id}",
            json={"quantity": 5},
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 404

    async def test_update_item_quantity_validation(self, client, buyer_user, test_product):
        """Валидация количества при обновлении."""
        await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 1},
            headers=auth_header(buyer_user["token"]),
        )
        response = await client.put(
            f"/cart/items/{test_product.id}",
            json={"quantity": -1},
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 422


class TestRemoveFromCart:
    """DELETE /cart/items/{product_id} - удаление товара из корзины."""

    async def test_remove_item_success(self, client, buyer_user, test_product):
        """Успешное удаление товара."""
        await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 1},
            headers=auth_header(buyer_user["token"]),
        )
        response = await client.delete(
            f"/cart/items/{test_product.id}",
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 204

    async def test_remove_item_not_in_cart(self, client, buyer_user, test_product):
        """Удаление товара, которого нет в корзине."""
        response = await client.delete(
            f"/cart/items/{test_product.id}",
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 404

    async def test_remove_item_clears_cart(self, client, buyer_user, test_product):
        """После удаления корзина пуста."""
        await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 1},
            headers=auth_header(buyer_user["token"]),
        )
        await client.delete(
            f"/cart/items/{test_product.id}",
            headers=auth_header(buyer_user["token"]),
        )
        response = await client.get("/cart/", headers=auth_header(buyer_user["token"]))
        data = response.json()
        assert len(data["items"]) == 0


class TestClearCart:
    """DELETE /cart/ - полная очистка корзины."""

    async def test_clear_cart_success(self, client, buyer_user, test_product, test_product2):
        """Успешная очистка корзины."""
        await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 1},
            headers=auth_header(buyer_user["token"]),
        )
        await client.post(
            "/cart/items",
            json={"product_id": test_product2.id, "quantity": 2},
            headers=auth_header(buyer_user["token"]),
        )
        response = await client.delete("/cart/", headers=auth_header(buyer_user["token"]))
        assert response.status_code == 204

        response = await client.get("/cart/", headers=auth_header(buyer_user["token"]))
        data = response.json()
        assert len(data["items"]) == 0
        assert data["total_quantity"] == 0

    async def test_clear_empty_cart(self, client, buyer_user):
        """Очистка пустой корзины."""
        response = await client.delete("/cart/", headers=auth_header(buyer_user["token"]))
        assert response.status_code == 204

    async def test_clear_cart_unauthorized(self, client):
        """Очистка корзины без авторизации."""
        response = await client.delete("/cart/")
        assert response.status_code == 401


def auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}
