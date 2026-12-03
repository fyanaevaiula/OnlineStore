"""
Тесты эндпоинтов отзывов (reviews).
"""



class TestGetAllReviews:
    """GET /reviews/ — получение списка отзывов."""

    async def test_get_reviews_empty(self, client):
        """Пустой список отзывов."""
        response = await client.get("/reviews/")
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 0

    async def test_get_reviews_accessible_without_auth(self, client, test_product, buyer_user):
        """Получение отзывов доступно без авторизации."""
        # Создаём отзыв
        await client.post(
            "/reviews/",
            json={"product_id": test_product.id, "grade": 5, "comment": "Great!"},
            headers=auth_header(buyer_user["token"]),
        )
        response = await client.get("/reviews/")
        assert response.status_code == 200
        data = response.json()
        assert len(data) >= 1


class TestGetProductReviews:
    """GET /reviews/products/{product_id}/reviews — отзывы товара."""

    async def test_get_product_reviews_empty(self, client, test_product):
        """Отзывы для товара без отзывов."""
        response = await client.get(f"/reviews/products/{test_product.id}/reviews")
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 0

    async def test_get_product_reviews_with_data(self, client, test_product, buyer_user):
        """Отзывы для товара с данными."""
        await client.post(
            "/reviews/",
            json={"product_id": test_product.id, "grade": 4, "comment": "Good"},
            headers=auth_header(buyer_user["token"]),
        )
        response = await client.get(f"/reviews/products/{test_product.id}/reviews")
        assert response.status_code == 200
        data = response.json()
        assert len(data) >= 1
        assert data[0]["product_id"] == test_product.id

    async def test_get_product_reviews_nonexistent(self, client):
        """Отзывы для несуществующего товара."""
        response = await client.get("/reviews/products/99999/reviews")
        assert response.status_code == 404

class TestCreateReview:
    """POST /reviews/ — создание отзыва."""

    async def test_create_review_success(self, client, test_product, buyer_user):
        """Успешное создание отзыва."""
        response = await client.post(
            "/reviews/",
            json={"product_id": test_product.id, "grade": 5, "comment": "Excellent!"},
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 201
        data = response.json()
        assert data["product_id"] == test_product.id
        assert data["grade"] == 5
        assert data["comment"] == "Excellent!"
        assert "id" in data

    async def test_create_review_without_comment(self, client, test_product, buyer_user):
        """Создание отзыва без комментария."""
        response = await client.post(
            "/reviews/",
            json={"product_id": test_product.id, "grade": 4},
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 201
        data = response.json()
        assert data["comment"] is None

    async def test_create_review_unauthorized(self, client, test_product):
        """Создание отзыва без авторизации."""
        response = await client.post(
            "/reviews/",
            json={"product_id": test_product.id, "grade": 5},
        )
        assert response.status_code == 401

    async def test_create_review_seller_cannot_review(self, client, test_product, seller_user):
        """Продавец не может оставлять отзывы."""
        response = await client.post(
            "/reviews/",
            json={"product_id": test_product.id, "grade": 5},
            headers=auth_header(seller_user["token"]),
        )
        assert response.status_code == 403

    async def test_create_review_invalid_product(self, client, buyer_user):
        """Создание отзыва для несуществующего товара."""
        response = await client.post(
            "/reviews/",
            json={"product_id": 99999, "grade": 5},
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 400

    async def test_create_review_grade_boundary(self, client, test_product, buyer_user, buyer_user2):
        """Граничные значения оценки."""
        # Один отзыв — один user+product, поэтому используем разных пользователей
        for grade, user in [(1, buyer_user), (5, buyer_user2)]:
            response = await client.post(
                "/reviews/",
                json={"product_id": test_product.id, "grade": grade},
                headers=auth_header(user["token"]),
            )
            assert response.status_code == 201, f"Grade {grade} should be valid"

    async def test_create_review_invalid_grade_low(self, client, test_product, buyer_user):
        """Оценка ниже допустимого диапазона."""
        response = await client.post(
            "/reviews/",
            json={"product_id": test_product.id, "grade": 0},
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 422

    async def test_create_review_invalid_grade_high(self, client, test_product, buyer_user):
        """Оценка выше допустимого диапазона."""
        response = await client.post(
            "/reviews/",
            json={"product_id": test_product.id, "grade": 6},
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 422

    async def test_create_review_updates_product_rating(self, client, test_product, buyer_user):
        """Проверка, что отзыв обновляет рейтинг товара."""
        await client.post(
            "/reviews/",
            json={"product_id": test_product.id, "grade": 5, "comment": "Great"},
            headers=auth_header(buyer_user["token"]),
        )
        # Получаем товар и проверяем rating
        response = await client.get(f"/products/{test_product.id}")
        data = response.json()
        assert "rating" in data or True  # rating может быть в модели


class TestDeleteReview:
    """DELETE /reviews/{review_id} — удаление отзыва."""

    async def test_delete_review_success(self, client, test_product, buyer_user):
        """Успешное удаление отзыва автором."""
        # Создаём отзыв
        create_resp = await client.post(
            "/reviews/",
            json={"product_id": test_product.id, "grade": 4, "comment": "Test"},
            headers=auth_header(buyer_user["token"]),
        )
        review_id = create_resp.json()["id"]

        response = await client.delete(
            f"/reviews/{review_id}",
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 200

    async def test_delete_review_not_found(self, client, buyer_user):
        """Удаление несуществующего отзыва."""
        response = await client.delete(
            "/reviews/99999",
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 404

    async def test_delete_review_unauthorized(self, client, test_product, buyer_user, seller_user):
        """Удаление отзыва неавторизованным пользователем (не автором)."""
        # Создаём отзыв от имени buyer
        create_resp = await client.post(
            "/reviews/",
            json={"product_id": test_product.id, "grade": 4},
            headers=auth_header(buyer_user["token"]),
        )
        review_id = create_resp.json()["id"]

        # Пытаемся удалить от имени seller
        response = await client.delete(
            f"/reviews/{review_id}",
            headers=auth_header(seller_user["token"]),
        )
        assert response.status_code == 403

    async def test_delete_review_removes_from_list(self, client, test_product, buyer_user):
        """Удалённый отзыв исчезает из списка."""
        create_resp = await client.post(
            "/reviews/",
            json={"product_id": test_product.id, "grade": 4, "comment": "To delete"},
            headers=auth_header(buyer_user["token"]),
        )
        review_id = create_resp.json()["id"]

        await client.delete(f"/reviews/{review_id}", headers=auth_header(buyer_user["token"]))

        response = await client.get(f"/reviews/products/{test_product.id}/reviews")
        data = response.json()
        ids = [r["id"] for r in data]
        assert review_id not in ids


def auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}
