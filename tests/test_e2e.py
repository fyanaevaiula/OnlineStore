"""
Сквозной E2E-тест: полный путь покупателя от регистрации до отзыва.
"""


class TestFullBuyerJourney:
    """
    POST /users/        — регистрация (201)
    POST /users/token   — логин (200)
    GET  /categories/   — просмотр категорий (200)
    GET  /products/     — просмотр товаров (200)
    POST /cart/items    — добавление в корзину (201)
    GET  /cart/         — проверка корзины (200)
    POST /orders/checkout — оформление заказа (201)
    GET  /orders/       — проверка заказов (200)
    GET  /orders/{id}   — деталь заказа (200)
    DELETE /orders/{id} — отмена заказа (204)
    POST /reviews/      — оставление отзыва (201)
    """

    async def test_buyer_journey_register_login_browse_checkout_review(
        self, client, seller_user, test_category, test_product, test_product2
    ):
        """Полный путь покупателя: регистрация → логин → просмотр → корзина → заказ → отзыв."""

        # ---- 1. Регистрация нового покупателя --------------------------------
        register_resp = await client.post(
            "/users/",
            json={
                "email": "newbuyer@e2e.com",
                "password": "12345678",
                "role": "buyer",
            },
        )
        assert register_resp.status_code == 201
        new_user_data = register_resp.json()
        assert new_user_data["email"] == "newbuyer@e2e.com"
        assert new_user_data["role"] == "buyer"
        new_user_id = new_user_data["id"]

        # ---- 2. Логин и получение токена ------------------------------------
        login_resp = await client.post(
            "/users/token",
            data={"username": "newbuyer@e2e.com", "password": "12345678"},
        )
        assert login_resp.status_code == 200
        access_token = login_resp.json()["access_token"]
        headers = {"Authorization": f"Bearer {access_token}"}

        # ---- 3. Просмотр категорий ------------------------------------------
        cats_resp = await client.get("/categories/")
        assert cats_resp.status_code == 200
        cats_data = cats_resp.json()
        assert len(cats_data) >= 1
        assert any(c["name"] == "Electronics" for c in cats_data)

        # ---- 4. Просмотр товаров --------------------------------------------
        prods_resp = await client.get("/products/")
        assert prods_resp.status_code == 200
        prods_data = prods_resp.json()
        assert prods_data["total"] >= 2
        product_ids = {p["id"] for p in prods_data["items"]}
        assert test_product.id in product_ids
        assert test_product2.id in product_ids

        # ---- 5. Добавление товаров в корзину --------------------------------
        # Добавляем Laptop (1 шт.)
        add_resp_1 = await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 1},
            headers=headers,
        )
        assert add_resp_1.status_code == 201

        # Добавляем Mouse (2 шт.)
        add_resp_2 = await client.post(
            "/cart/items",
            json={"product_id": test_product2.id, "quantity": 2},
            headers=headers,
        )
        assert add_resp_2.status_code == 201

        # ---- 6. Проверка корзины --------------------------------------------
        cart_resp = await client.get("/cart/", headers=headers)
        assert cart_resp.status_code == 200
        cart_data = cart_resp.json()
        assert cart_data["user_id"] == new_user_id
        assert len(cart_data["items"]) == 2
        assert cart_data["total_quantity"] == 3  # 1 + 2

        # Проверяем общую сумму
        laptop_price = float(test_product.price)  # 999.99
        mouse_price = float(test_product2.price)  # 29.99
        expected_total = round(laptop_price * 1 + mouse_price * 2, 2)
        assert cart_data["total_price"] == expected_total

        # ---- 7. Оформление заказа -------------------------------------------
        checkout_resp = await client.post("/orders/checkout", headers=headers)
        assert checkout_resp.status_code == 201
        order_data = checkout_resp.json()
        assert order_data["status"] == "pending"
        assert order_data["user_id"] == new_user_id
        assert order_data["total_amount"] == expected_total
        assert len(order_data["items"]) == 2

        order_id = order_data["id"]

        # ---- 8. Проверка, что корзина опустошена ----------------------------
        cart_after_resp = await client.get("/cart/", headers=headers)
        assert cart_after_resp.status_code == 200
        cart_after_data = cart_after_resp.json()
        assert len(cart_after_data["items"]) == 0
        assert cart_after_data["total_quantity"] == 0

        # ---- 9. Проверка уменьшения остатков на складе ----------------------
        product_after = await client.get(f"/products/{test_product.id}")
        assert product_after.json()["stock"] == test_product.stock - 1

        product2_after = await client.get(f"/products/{test_product2.id}")
        assert product2_after.json()["stock"] == test_product2.stock - 2

        # ---- 10. Просмотр заказов покупателя --------------------------------
        orders_resp = await client.get("/orders/", headers=headers)
        assert orders_resp.status_code == 200
        orders_data = orders_resp.json()
        assert orders_data["total"] >= 1
        assert any(o["id"] == order_id for o in orders_data["items"])

        # ---- 11. Получение детали заказа ------------------------------------
        order_detail_resp = await client.get(f"/orders/{order_id}", headers=headers)
        assert order_detail_resp.status_code == 200
        detail = order_detail_resp.json()
        assert detail["id"] == order_id
        assert detail["total_amount"] == expected_total
        assert len(detail["items"]) == 2

        # ---- 12. Отмена заказа и возврат на склад ---------------------------
        cancel_resp = await client.delete(f"/orders/{order_id}", headers=headers)
        assert cancel_resp.status_code == 204

        # Проверяем, что остатки вернулись
        product_restored = await client.get(f"/products/{test_product.id}")
        assert product_restored.json()["stock"] == test_product.stock

        product2_restored = await client.get(f"/products/{test_product2.id}")
        assert product2_restored.json()["stock"] == test_product2.stock

        # ---- 13. Оформление нового заказа (чтобы был товар для отзыва) ------
        await client.post(
            "/cart/items",
            json={"product_id": test_product.id, "quantity": 1},
            headers=headers,
        )
        checkout_resp_2 = await client.post("/orders/checkout", headers=headers)
        assert checkout_resp_2.status_code == 201

        # ---- 14. Оставление отзыва ------------------------------------------
        review_resp = await client.post(
            "/reviews/",
            json={
                "product_id": test_product.id,
                "comment": "Отличный ноутбук!",
                "grade": 5,
            },
            headers=headers,
        )
        assert review_resp.status_code == 201
        review_data = review_resp.json()
        assert review_data["user_id"] == new_user_id
        assert review_data["product_id"] == test_product.id
        assert review_data["grade"] == 5
        assert review_data["comment"] == "Отличный ноутбук!"

        # ---- 15. Проверка, что отзыв появился в списке -----------------------
        reviews_resp = await client.get(
            f"/reviews/products/{test_product.id}/reviews"
        )
        assert reviews_resp.status_code == 200
        reviews_list = reviews_resp.json()
        assert len(reviews_list) >= 1
        assert any(
            r["comment"] == "Отличный ноутбук!" and r["grade"] == 5
            for r in reviews_list
        )

        # ---- 16. Проверка, что отзыв виден в общем списке -------------------
        all_reviews_resp = await client.get("/reviews/")
        assert all_reviews_resp.status_code == 200
        all_reviews = all_reviews_resp.json()
        assert any(
            r["product_id"] == test_product.id and r["grade"] == 5
            for r in all_reviews
        )
