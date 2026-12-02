"""
Тесты эндпоинтов категорий (categories).
"""



class TestGetAllCategories:
    """GET /categories/ - получение списка всех категорий."""

    async def test_get_categories_empty(self, client):
        """Пустой список категорий возвращает 200."""
        response = await client.get("/categories/")
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 0

    async def test_get_categories_with_data(self, client, test_category, admin_user):
        """Список категорий содержит созданную категорию."""
        response = await client.get("/categories/", headers=auth_header(admin_user["token"]))
        assert response.status_code == 200
        data = response.json()
        assert len(data) >= 1
        assert data[0]["name"] == "Electronics"
        assert data[0]["is_active"] is True

    async def test_categories_response_fields(self, client, test_category, admin_user):
        """Проверка наличия всех обязательных полей в ответе."""
        response = await client.get("/categories/", headers=auth_header(admin_user["token"]))
        data = response.json()
        category = data[0]
        assert "id" in category
        assert "name" in category
        assert "is_active" in category


class TestCreateCategory:
    """POST /categories/ - создание категории."""

    async def test_create_category_success(self, client, admin_user):
        """Успешное создание категории администратором."""
        response = await client.post(
            "/categories/",
            json={"name": "Books"},
            headers=auth_header(admin_user["token"]),
        )
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Books"
        assert data["is_active"] is True
        assert "id" in data

    async def test_create_category_duplicate_name(self, client, test_category, admin_user):
        """Создание категории с дублирующимся именем."""
        # Первая категория уже создана через fixture
        response = await client.post(
            "/categories/",
            json={"name": "Electronics"},
            headers=auth_header(admin_user["token"]),
        )
        # БД не имеет уникального ограничения на name, поэтому 201
        assert response.status_code == 201

    async def test_create_category_name_too_short(self, client, admin_user):
        """Создание категории с именем менее 3 символов."""
        response = await client.post(
            "/categories/",
            json={"name": "AB"},
            headers=auth_header(admin_user["token"]),
        )
        assert response.status_code == 422

    async def test_create_category_name_too_long(self, client, admin_user):
        """Создание категории с именем более 50 символов."""
        response = await client.post(
            "/categories/",
            json={"name": "A" * 51},
            headers=auth_header(admin_user["token"]),
        )
        assert response.status_code == 422

    async def test_create_category_unauthorized(self, client, buyer_user):
        """Попытка создания категории не-администратором."""
        response = await client.post(
            "/categories/",
            json={"name": "Books"},
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 403

    async def test_create_category_no_auth(self, client):
        """Попытка создания категории без авторизации."""
        response = await client.post(
            "/categories/",
            json={"name": "Books"},
        )
        assert response.status_code == 401

    async def test_create_category_with_leading_spaces(self, client, admin_user):
        """Создание категории с пробелами в начале — API их strip-ит."""
        response = await client.post(
            "/categories/",
            json={"name": " Books"},
            headers=auth_header(admin_user["token"]),
        )
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Books"


class TestUpdateCategory:
    """PUT /categories/{category_id} - обновление категории."""

    async def test_update_category_success(self, client, test_category, admin_user):
        """Успешное обновление категории."""
        response = await client.put(
            f"/categories/{test_category.id}",
            json={"name": "Updated Electronics"},
            headers=auth_header(admin_user["token"]),
        )
        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Updated Electronics"

    async def test_update_category_not_found(self, client, admin_user):
        """Обновление несуществующей категории."""
        response = await client.put(
            "/categories/99999",
            json={"name": "Nonexistent"},
            headers=auth_header(admin_user["token"]),
        )
        assert response.status_code == 404

    async def test_update_category_unauthorized(self, client, test_category, buyer_user):
        """Обновление категории не-администратором."""
        response = await client.put(
            f"/categories/{test_category.id}",
            json={"name": "Hacked"},
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 403

    async def test_update_category_name_validation(self, client, test_category, admin_user):
        """Валидация имени при обновлении."""
        response = await client.put(
            f"/categories/{test_category.id}",
            json={"name": "AB"},
            headers=auth_header(admin_user["token"]),
        )
        assert response.status_code == 422


class TestDeleteCategory:
    """DELETE /categories/{category_id} - удаление категории."""

    async def test_delete_category_success(self, client, test_category, admin_user):
        """Успешное удаление категории."""
        response = await client.delete(
            f"/categories/{test_category.id}",
            headers=auth_header(admin_user["token"]),
        )
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "success"

    async def test_delete_category_not_found(self, client, admin_user):
        """Удаление несуществующей категории."""
        response = await client.delete(
            "/categories/99999",
            headers=auth_header(admin_user["token"]),
        )
        assert response.status_code == 404

    async def test_delete_category_unauthorized(self, client, test_category, buyer_user):
        """Удаление категории не-администратором."""
        response = await client.delete(
            f"/categories/{test_category.id}",
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 403

    async def test_delete_category_soft_deletes(self, client, test_category, admin_user):
        """Проверка, что удаление - логическое (is_active=False)."""
        await client.delete(
            f"/categories/{test_category.id}",
            headers=auth_header(admin_user["token"]),
        )
        # После удаления категория не должна появиться в списке
        response = await client.get("/categories/", headers=auth_header(admin_user["token"]))
        data = response.json()
        names = [c["name"] for c in data]
        assert "Electronics" not in names

    async def test_delete_category_twice(self, client, test_category, admin_user):
        """Повторное удаление уже удалённой категории."""
        await client.delete(
            f"/categories/{test_category.id}",
            headers=auth_header(admin_user["token"]),
        )
        response = await client.delete(
            f"/categories/{test_category.id}",
            headers=auth_header(admin_user["token"]),
        )
        assert response.status_code == 404


def auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}
