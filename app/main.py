import asyncio
import json
import sys
from decimal import Decimal

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from loguru import logger

logger.add(
    "info.log", 
    format="{time} - {level} - {message}", 
    level="INFO", 
    enqueue=True)

from fastapi.staticfiles import StaticFiles

from app.database import Base, engine
from app.redis_depends import close_redis
from app.routers import cart, categories, orders, products, reviews, users
from app.stock_sync import start_stock_sync_listener, stop_stock_sync_listener

# Настройка event loop policy для Windows (Python 3.12+)
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


# JSON encoder для поддержки Decimal
class DecimalEncoder(json.JSONEncoder):
    """Кодировщик JSON, который преобразует Decimal в float."""

    def default(self, obj):
        if isinstance(obj, Decimal):
            return float(obj)
        return super().default(obj)


def decode_decimal(obj):
    """Рекурсивно преобразует '' с Decimal."""
    if isinstance(obj, dict):
        return {k: decode_decimal(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [decode_decimal(item) for item in obj]
    elif isinstance(obj, Decimal):
        return float(obj)
    return obj


class DecimalJSONResponse(JSONResponse):
    """JSONResponse с поддержкой Decimal."""

    def render(self, content) -> bytes:
        """Рендерит контент с правильной сериализацией Decimal."""
        from pydantic import BaseModel

        if isinstance(content, BaseModel):
            content = decode_decimal(content.model_dump())
        elif isinstance(content, dict):
            content = decode_decimal(content)
        elif hasattr(content, "__iter__") and not isinstance(content, str):
            processed = []
            for item in content:
                if hasattr(item, "model_dump"):
                    processed.append(decode_decimal(item.model_dump()))
                elif hasattr(item, "__dict__"):
                    processed.append(decode_decimal(item.__dict__))
                else:
                    processed.append(decode_decimal(item))
            content = processed
        return super().render(content)


# Создаём приложение FastAPI
app = FastAPI(
    title="FastAPI Интернет-магазин",
    version="0.1.0",
    response_class=DecimalJSONResponse,
)

from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


@app.middleware("http")
async def log_middleware(request: Request, call_next):
    log_id = str(uuid4())
    with logger.contextualize(log_id=log_id):
        try:
            response = await call_next(request)
            if response.status_code in [401, 402, 403, 404]:
                logger.warning(f"Request to {request.url.path} failed")
            else:
                logger.info("Successfully accessed " + request.url.path)
        except Exception as ex:
            logger.error(f"Request to {request.url.path} failed: {ex}")
            response = JSONResponse(content={"success": False}, status_code=500)
        return response


app.mount("/media", StaticFiles(directory="media"), name="media")

# Подключаем маршруты категорий
app.include_router(categories.router)
app.include_router(products.router)
app.include_router(users.router)
app.include_router(reviews.router)
app.include_router(cart.router)
app.include_router(orders.router)


# Корневой эндпоинт для проверки
@app.get("/")
async def root():
    """
    Корневой маршрут, подтверждающий, что API работает.
    """
    return {"message": "Добро пожаловать в API интернет-магазина!"}


@app.on_event("startup")
async def startup():
    """
    Создаёт таблицы при запуске приложения.
    Запускает фоновый слушатель синхронизации остатков.
    """
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    start_stock_sync_listener()


@app.on_event("shutdown")
async def shutdown():
    """
    Закрывает соединение с Redis при остановке приложения.
    Останавливает фоновый слушатель синхронизации остатков.
    """
    stop_stock_sync_listener()
    await close_redis()
