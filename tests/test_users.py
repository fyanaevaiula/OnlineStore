"""
Тесты эндпоинтов пользователей (users).
"""



class TestCreateUser:
    """POST /users/ — регистрация пользователя."""

    async def test_create_user_success(self, client):
        """Успешная регистрация пользователя."""
        response = await client.post(
            "/users/",
            json={
                "email": "newuser@example.com",
                "password": "12345678",
                "role": "buyer",
            },
        )
        assert response.status_code == 201
        data = response.json()
        assert data["email"] == "newuser@example.com"
        assert data["role"] == "buyer"
        assert data["is_active"] is True
        assert "id" in data

    async def test_create_user_duplicate_email(self, client):
        """Регистрация с уже существующим email."""
        payload = {
            "email": "dup@example.com",
            "password": "12345678",
            "role": "buyer",
        }
        await client.post("/users/", json=payload)
        response = await client.post("/users/", json=payload)
        assert response.status_code == 409

    async def test_create_user_invalid_email(self, client):
        """Регистрация с некорректным email."""
        response = await client.post(
            "/users/",
            json={
                "email": "not-an-email",
                "password": "12345678",
                "role": "buyer",
            },
        )
        assert response.status_code == 422

    async def test_create_user_weak_password(self, client):
        """Регистрация с слабым паролем."""
        response = await client.post(
            "/users/",
            json={
                "email": "weak@example.com",
                "password": "12345",
                "role": "buyer",
            },
        )
        assert response.status_code == 422

    async def test_create_user_password_with_letters(self, client):
        """Регистрация с паролем, содержащим буквы."""
        response = await client.post(
            "/users/",
            json={
                "email": "letter@example.com",
                "password": "abcdefgh",
                "role": "buyer",
            },
        )
        assert response.status_code == 422

    async def test_create_user_all_roles(self, client):
        """Регистрация с каждой из допустимых ролей."""
        for role in ["buyer", "seller", "admin"]:
            response = await client.post(
                "/users/",
                json={
                    "email": f"{role}_test@example.com",
                    "password": "12345678",
                    "role": role,
                },
            )
            assert response.status_code == 201, f"Failed for role {role}"
            assert response.json()["role"] == role

    async def test_create_user_email_lowercase(self, client):
        """Email приводится к нижнему регистру."""
        response = await client.post(
            "/users/",
            json={
                "email": "UPPER@EXAMPLE.COM",
                "password": "12345678",
                "role": "buyer",
            },
        )
        assert response.status_code == 201
        assert response.json()["email"] == "upper@example.com"


class TestGetAllUsers:
    """GET /users/ — получение списка пользователей."""

    async def test_get_users_requires_admin(self, client, buyer_user):
        """Получение списка пользователей требует роли admin."""
        response = await client.get("/users/", headers=auth_header(buyer_user["token"]))
        assert response.status_code == 403

    async def test_get_users_empty(self, client, admin_user, db_session):
        """Список содержит только админа (других пользователей нет)."""
        response = await client.get("/users/", headers=auth_header(admin_user["token"]))
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["email"] == "admin@test.com"

    async def test_get_users_includes_active_only(self, client, admin_user, db_session):
        """Список содержит только активных пользователей."""
        from app.auth import hash_password
        from app.models.users import User as UserModel

        inactive = UserModel(
            email="inactive@test.com",
            hashed_password=hash_password("12345678"),
            role="buyer",
            is_active=False,
        )
        db_session.add(inactive)
        await db_session.commit()

        response = await client.get("/users/", headers=auth_header(admin_user["token"]))
        data = response.json()
        emails = [u["email"] for u in data]
        assert "inactive@test.com" not in emails


class TestGetUserById:
    """GET /users/{user_id} — получение пользователя по ID."""

    async def test_get_user_by_id_success(self, client, buyer_user, admin_user):
        """Успешное получение пользователя."""
        response = await client.get(
            f"/users/{buyer_user['user'].id}",
            headers=auth_header(admin_user["token"]),
        )
        assert response.status_code == 200
        assert response.json()["email"] == "buyer@test.com"

    async def test_get_user_by_id_not_found(self, client, admin_user):
        """Получение несуществующего пользователя."""
        response = await client.get(
            "/users/99999",
            headers=auth_header(admin_user["token"]),
        )
        assert response.status_code == 404

    async def test_get_user_by_id_not_active(self, client, admin_user, db_session):
        """Получение неактивного пользователя возвращает 404."""
        from app.auth import hash_password
        from app.models.users import User as UserModel

        user = UserModel(
            email="inactive_get@test.com",
            hashed_password=hash_password("12345678"),
            role="buyer",
            is_active=False,
        )
        db_session.add(user)
        await db_session.commit()
        user_id = user.id

        response = await client.get(
            f"/users/{user_id}",
            headers=auth_header(admin_user["token"]),
        )
        assert response.status_code == 404


class TestDeleteUser:
    """DELETE /users/{user_id} — удаление пользователя."""

    async def test_delete_user_success(self, client, buyer_user, admin_user):
        """Успешное удаление пользователя."""
        response = await client.delete(
            f"/users/{buyer_user['user'].id}",
            headers=auth_header(admin_user["token"]),
        )
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "success"

    async def test_delete_user_not_found(self, client, admin_user):
        """Удаление несуществующего пользователя."""
        response = await client.delete(
            "/users/99999",
            headers=auth_header(admin_user["token"]),
        )
        assert response.status_code == 404

    async def test_delete_user_unauthorized(self, client, buyer_user):
        """Удаление пользователя не-администратором."""
        response = await client.delete(
            f"/users/{buyer_user['user'].id}",
            headers=auth_header(buyer_user["token"]),
        )
        assert response.status_code == 403

    async def test_delete_user_removes_from_list(self, client, buyer_user, admin_user):
        """Удалённый пользователь исчезает из списка."""
        user_id = buyer_user["user"].id
        await client.delete(f"/users/{user_id}", headers=auth_header(admin_user["token"]))

        response = await client.get("/users/", headers=auth_header(admin_user["token"]))
        data = response.json()
        emails = [u["email"] for u in data]
        assert "buyer@test.com" not in emails

    async def test_delete_user_twice(self, client, buyer_user, admin_user):
        """Повторное удаление пользователя."""
        user_id = buyer_user["user"].id
        await client.delete(f"/users/{user_id}", headers=auth_header(admin_user["token"]))
        response = await client.delete(f"/users/{user_id}", headers=auth_header(admin_user["token"]))
        assert response.status_code == 404


class TestLogin:
    """POST /users/token — аутентификация."""

    async def test_login_success(self, client):
        """Успешная аутентификация."""
        # Сначала регистрируем пользователя
        await client.post(
            "/users/",
            json={
                "email": "login@test.com",
                "password": "12345678",
                "role": "buyer",
            },
        )
        response = await client.post(
            "/users/token",
            data={
                "username": "login@test.com",
                "password": "12345678",
            },
        )
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert "refresh_token" in data
        assert data["token_type"] == "bearer"

    async def test_login_wrong_password(self, client):
        """Аутентификация с неверным паролем."""
        await client.post(
            "/users/",
            json={
                "email": "pw@test.com",
                "password": "12345678",
                "role": "buyer",
            },
        )
        response = await client.post(
            "/users/token",
            data={
                "username": "pw@test.com",
                "password": "wrongpassword",
            },
        )
        assert response.status_code == 401

    async def test_login_nonexistent_user(self, client):
        """Аутентификация несуществующего пользователя."""
        response = await client.post(
            "/users/token",
            data={
                "username": "nouser@test.com",
                "password": "12345678",
            },
        )
        assert response.status_code == 401

    async def test_login_inactive_user(self, client, db_session):
        """Аутентификация неактивного пользователя."""
        from app.auth import hash_password
        from app.models.users import User as UserModel

        user = UserModel(
            email="inactive_login@test.com",
            hashed_password=hash_password("12345678"),
            role="buyer",
            is_active=False,
        )
        db_session.add(user)
        await db_session.commit()

        response = await client.post(
            "/users/token",
            data={
                "username": "inactive_login@test.com",
                "password": "12345678",
            },
        )
        assert response.status_code == 401


class TestRefreshToken:
    """POST /users/refresh-token — обновление токена."""

    async def test_refresh_token_success(self, client):
        """Успешное обновление refresh-токена."""
        # Регистрируем и логинимся
        await client.post(
            "/users/",
            json={
                "email": "refresh@test.com",
                "password": "12345678",
                "role": "buyer",
            },
        )
        login_resp = await client.post(
            "/users/token",
            data={
                "username": "refresh@test.com",
                "password": "12345678",
            },
        )
        refresh_token = login_resp.json()["refresh_token"]

        response = await client.post(
            "/users/refresh-token",
            json={"refresh_token": refresh_token},
        )
        assert response.status_code == 200
        data = response.json()
        assert "refresh_token" in data
        assert data["token_type"] == "bearer"

    async def test_refresh_token_invalid(self, client):
        """Обновление с невалидным токеном."""
        response = await client.post(
            "/users/refresh-token",
            json={"refresh_token": "invalid_token_here"},
        )
        assert response.status_code == 401

    async def test_refresh_token_wrong_type(self, client):
        """Обновление с access-токеном вместо refresh."""
        # Сначала получим access-токен
        await client.post(
            "/users/",
            json={
                "email": "accesstype@test.com",
                "password": "12345678",
                "role": "buyer",
            },
        )
        login_resp = await client.post(
            "/users/token",
            data={
                "username": "accesstype@test.com",
                "password": "12345678",
            },
        )
        access_token = login_resp.json()["access_token"]

        response = await client.post(
            "/users/refresh-token",
            json={"refresh_token": access_token},
        )
        assert response.status_code == 401


def auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}
