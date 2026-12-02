"""
Тесты эндпоинтов заказов (orders).
"""


class TestListOrders:
    """GET /orders/ - получение списка заказов."""

    async def test_list_orders_empty(self, client, buyer_user):
        """Пустой список заказов."""
        response = await client.get("/orders/", headers=auth_header(buyer_user["token"]))
        assert response.status_code == 200
        data = response.json()
        assert "items" in data
        assert data["items"] == []
        assert data["total"] == 0

    async def test_list_orders_with_data(self, client, buyer_user, test_product):
        """Список заказов с данными."""
        # Создаём заказ через checkout
        await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 1},
            headers=auth_header(buyer_user["token"]),
        )
        await client.post("/orders/checkout", headers=auth_header(buyer_user["token"]))

        response = await client.get("/orders/", headers=auth_header(buyer_user["token"]))
        data = response.json()
        assert data["total"] >= 1
        assert len(data["items"]) >= 1

    async def test_list_orders_unauthorized(self, client):
        """Получение списка заказов без авторизации."""
        response = await client.get("/orders/")
        assert response.status_code == 401

    async def test_list_orders_seller_cannot_access(self, client, seller_user):
        """Продавец не может получить заказы."""
        response = await client.get("/orders/", headers=auth_header(seller_user["token"]))
        assert response.status_code == 403

    async def test_list_orders_pagination(self, client, buyer_user, test_product):
        """Пагинация заказов."""
        # Создаём корзину
        await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 1},
            headers=auth_header(buyer_user["token"]),
        )
        await client.post("/orders/checkout", headers=auth_header(buyer_user["token"]))

        response = await client.get("/orders/?page_size=1", headers=auth_header(buyer_user["token"]))
        data = response.json()
        assert data["page"] == 1
        assert data["page_size"] == 1


class TestGetOrder:
    """GET /orders/{order_id} - получение заказа."""

    async def test_get_order_success(self, client, buyer_user, test_product):
        """Успешное получение заказа."""
        await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 1},
            headers=auth_header(buyer_user["token"]),
        )
        checkout_resp = await client.post("/orders/checkout", headers=auth_header(buyer_user["token"]))
        order_id = checkout_resp.json()["id"]

        response = await client.get(
            f"/orders/{order_id}",
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == order_id
        assert data["user_id"] == buyer_user["user"].id

    async def test_get_order_not_found(self, client, buyer_user):
        """Получение несуществующего заказа."""
        response = await client.get(
            "/orders/99999",
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 404

    async def test_get_order_other_user(self, client, buyer_user, test_product, buyer_user2):
        """Получение чужого заказа другим покупателем."""
        # Создаём заказ от имени buyer_user
        await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 1},
            headers=auth_header(buyer_user["token"]),
        )
        checkout_resp = await client.post("/orders/checkout", headers=auth_header(buyer_user["token"]))
        order_id = checkout_resp.json()["id"]

        # Пытаемся получить от имени другого покупателя
        response = await client.get(
            f"/orders/{order_id}",
            headers=auth_header(buyer_user2["token"]),
        )
        assert response.status_code == 404


class TestCheckout:
    """POST /orders/checkout - оформление заказа."""

    async def test_checkout_success(self, client, buyer_user, test_product):
        """Успешное оформление заказа."""
        await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 1},
            headers=auth_header(buyer_user["token"]),
        )
        response = await client.post("/orders/checkout", headers=auth_header(buyer_user["token"]))
        assert response.status_code == 201
        data = response.json()
        assert data["status"] == "pending"
        assert data["total_amount"] > 0
        assert len(data["items"]) >= 1

    async def test_checkout_empty_cart(self, client, buyer_user):
        """Оформление пустой корзины."""
        response = await client.post("/orders/checkout", headers=auth_header(buyer_user["token"]))
        assert response.status_code == 400

    async def test_checkout_unauthorized(self, client):
        """Оформление без авторизации."""
        response = await client.post("/orders/checkout")
        assert response.status_code == 401

    async def test_checkout_seller_cannot_checkout(self, client, test_product, seller_user):
        """Продавец не может оформить заказ."""
        await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 1},
            headers=auth_header(seller_user["token"]),
        )
        response = await client.post("/orders/checkout", headers=auth_header(seller_user["token"]))
        assert response.status_code == 403

    async def test_checkout_clears_cart(self, client, buyer_user, test_product):
        """После оформления корзина очищается."""
        await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 2},
            headers=auth_header(buyer_user["token"]),
        )
        await client.post("/orders/checkout", headers=auth_header(buyer_user["token"]))

        response = await client.get("/cart/", headers=auth_header(buyer_user["token"]))
        data = response.json()
        assert len(data["items"]) == 0
        assert data["total_quantity"] == 0

    async def test_checkout_reduces_stock(self, client, buyer_user, test_product):
        """Проверка уменьшения остатков на складе."""
        initial_stock = test_product.stock
        await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 1},
            headers=auth_header(buyer_user["token"]),
        )
        await client.post("/orders/checkout", headers=auth_header(buyer_user["token"]))

        # Проверяем остаток
        response = await client.get(f"/products/{test_product.id}")
        data = response.json()
        assert data["stock"] == initial_stock - 1

    async def test_checkout_insufficient_stock(self, client, buyer_user, test_product):
        """Оформление при недостатке товара на складе."""
        await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": test_product.stock + 100},
            headers=auth_header(buyer_user["token"]),
        )
        response = await client.post("/orders/checkout", headers=auth_header(buyer_user["token"]))
        assert response.status_code == 400

    async def test_checkout_multiple_products(self, client, buyer_user, test_product, test_product2):
        """Оформление заказа с несколькими товарами."""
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
        response = await client.post("/orders/checkout", headers=auth_header(buyer_user["token"]))
        assert response.status_code == 201
        data = response.json()
        assert len(data["items"]) == 2

    async def test_checkout_total_amount_calculation(self, client, buyer_user, test_product):
        """Проверка расчёта общей суммы."""
        price = float(test_product.price)
        quantity = 3
        expected_total = round(price * quantity, 2)

        await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": quantity},
            headers=auth_header(buyer_user["token"]),
        )
        response = await client.post("/orders/checkout", headers=auth_header(buyer_user["token"]))
        data = response.json()
        assert data["total_amount"] == expected_total


class TestDeleteOrder:
    """DELETE /orders/{order_id} - удаление заказа."""

    async def test_delete_order_success(self, client, buyer_user, test_product):
        """Успешное удаление заказа."""
        await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 1},
            headers=auth_header(buyer_user["token"]),
        )
        checkout_resp = await client.post("/orders/checkout", headers=auth_header(buyer_user["token"]))
        order_id = checkout_resp.json()["id"]

        response = await client.delete(
            f"/orders/{order_id}",
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 204

    async def test_delete_order_not_found(self, client, buyer_user):
        """Удаление несуществующего заказа."""
        response = await client.delete(
            "/orders/99999",
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 404

    async def test_delete_order_restores_stock(self, client, buyer_user, test_product):
        """Удаление заказа возвращает товар на склад."""
        initial_stock = test_product.stock
        quantity = 2

        await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": quantity},
            headers=auth_header(buyer_user["token"]),
        )
        await client.post("/orders/checkout", headers=auth_header(buyer_user["token"]))

        # Получаем order_id и удаляем
        response = await client.get("/orders/", headers=auth_header(buyer_user["token"]))
        order_id = response.json()["items"][0]["id"]

        await client.delete(f"/orders/{order_id}", headers=auth_header(buyer_user["token"]))

        # Проверяем, что stock вернулся
        response = await client.get(f"/products/{test_product.id}")
        data = response.json()
        assert data["stock"] == initial_stock

    async def test_delete_order_unauthorized(self, client):
        """Удаление заказа без авторизации."""
        response = await client.delete("/orders/1")
        assert response.status_code == 401

    async def test_delete_order_other_user(self, client, buyer_user, test_product, buyer_user2):
        """Удаление чужого заказа другим покупателем."""
        await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 1},
            headers=auth_header(buyer_user["token"]),
        )
        checkout_resp = await client.post("/orders/checkout", headers=auth_header(buyer_user["token"]))
        order_id = checkout_resp.json()["id"]

        response = await client.delete(
            f"/orders/{order_id}",
            headers=auth_header(buyer_user2["token"]),
        )
        assert response.status_code == 404

    async def test_delete_order_twice(self, client, buyer_user, test_product):
        """Повторное удаление заказа."""
        await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 1},
            headers=auth_header(buyer_user["token"]),
        )
        checkout_resp = await client.post("/orders/checkout", headers=auth_header(buyer_user["token"]))
        order_id = checkout_resp.json()["id"]

        await client.delete(f"/orders/{order_id}", headers=auth_header(buyer_user["token"]))
        response = await client.delete(f"/orders/{order_id}", headers=auth_header(buyer_user["token"]))
        assert response.status_code == 404


def auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}
