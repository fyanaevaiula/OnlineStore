import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import (
    create_access_token,
    create_refresh_token,
    get_current_admin,
    hash_password,
    verify_password,
)
from app.config import ALGORITHM, SECRET_KEY
from app.db_depends import get_async_db
from app.email_service import send_welcome_email
from app.models.users import User as UserModel
from app.schemas import RefreshTokenRequest, UserCreate
from app.schemas import User as UserSchema

router = APIRouter(prefix="/users", tags=["users"])


@router.post("/", response_model=UserSchema, status_code=status.HTTP_201_CREATED)
async def create_user(
    user: UserCreate,
    db: AsyncSession = Depends(get_async_db),
):
    """
    Регистрирует нового пользователя с ролью 'buyer', 'seller' или 'admin'.
    После регистрации в фоне отправляется welcome-email.
    """
    try:
        # Проверка уникальности email
        result = await db.scalars(
            select(UserModel).where(UserModel.email == user.email)
        )
        if result.first():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="Email already registered"
            )

        # Создание объекта пользователя с хешированным паролем
        db_user = UserModel(
            email=user.email,
            hashed_password=hash_password(user.password),
            role=user.role,
            is_active=True,
        )

        # Добавление в сессию и сохранение в базе
        db.add(db_user)
        await db.commit()
        await db.refresh(db_user)

        # Отправка welcome-письма в фоновом режиме
        send_welcome_email.delay(user.email)

        return db_user
    except HTTPException:
        raise
    except Exception as e:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error creating user: {e!s}",
        )


@router.get("/", response_model=list[UserSchema])
async def get_all_users(
    db: AsyncSession = Depends(get_async_db),
    current_user: UserModel = Depends(get_current_admin),
):
    """
    Возвращает список всех зарегистрированных пользователей.
    Доступ: Только администраторы.
    """
    stmt = select(UserModel).where(UserModel.is_active == True)
    users = (await db.execute(stmt)).scalars().all()
    return users


@router.get("/{user_id}", response_model=UserSchema)
async def get_user_by_id(
    user_id: int,
    db: AsyncSession = Depends(get_async_db),
    current_user: UserModel = Depends(get_current_admin),
):
    """
    Возвращает пользователя по ID.
    Доступ: Только администраторы.
    """
    stmt = select(UserModel).where(UserModel.id == user_id, UserModel.is_active == True)
    user = (await db.execute(stmt)).scalars().first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.delete("/{user_id}", status_code=status.HTTP_200_OK)
async def delete_user(
    user_id: int,
    db: AsyncSession = Depends(get_async_db),
    current_user: UserModel = Depends(get_current_admin),
):
    """
    Логически удаляет пользователя по его ID, устанавливая is_active=False.
    Доступ: Только администраторы.
    """
    stmt = select(UserModel).where(UserModel.id == user_id, UserModel.is_active == True)
    user = (await db.execute(stmt)).scalars().first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    await db.execute(
        update(UserModel).where(UserModel.id == user_id).values(is_active=False)
    )
    await db.commit()

    return {"status": "success", "message": "User marked as inactive"}


@router.post("/token")
async def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: AsyncSession = Depends(get_async_db),
):
    """
    Аутентифицирует пользователя и возвращает access_token и refresh_token.
    """
    result = await db.scalars(
        select(UserModel).where(
            UserModel.email == form_data.username, UserModel.is_active == True
        )
    )
    user = result.first()
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    access_token = create_access_token(
        data={"sub": user.email, "role": user.role, "id": user.id}
    )
    refresh_token = create_refresh_token(
        data={"sub": user.email, "role": user.role, "id": user.id}
    )
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
    }


@router.post("/refresh-token")
async def refresh_token(
    body: RefreshTokenRequest,
    db: AsyncSession = Depends(get_async_db),
):
    """
    Обновляет refresh-токен, принимая старый refresh-токен в теле запроса.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate refresh token",
        headers={"WWW-Authenticate": "Bearer"},
    )

    old_refresh_token = body.refresh_token

    try:
        payload = jwt.decode(old_refresh_token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str | None = payload.get("sub")
        token_type: str | None = payload.get("token_type")

        # Проверяем, что токен действительно refresh
        if email is None or token_type != "refresh":
            raise credentials_exception

    except jwt.ExpiredSignatureError:
        # refresh-токен истёк
        raise credentials_exception
    except jwt.PyJWTError:
        # подпись неверна или токен повреждён
        raise credentials_exception

    # Проверяем, что пользователь существует и активен
    result = await db.scalars(
        select(UserModel).where(UserModel.email == email, UserModel.is_active == True)
    )
    user = result.first()
    if user is None:
        raise credentials_exception

    # Генерируем новый refresh-токен
    new_refresh_token = create_refresh_token(
        data={"sub": user.email, "role": user.role, "id": user.id}
    )

    return {
        "refresh_token": new_refresh_token,
        "token_type": "bearer",
    }
