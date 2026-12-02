import json
import time
from collections.abc import Callable
from functools import wraps

from loguru import logger
from redis.asyncio import Redis

from app.config import CACHE_TTL


async def get_cached(redis_client: Redis, cache_key: str) -> dict | None:
    """
    Получает данные из кэша и возвращает их.
    """
    cached_data = await redis_client.get(cache_key)
    if cached_data:
        ts = await redis_client.get(f"{cache_key}:ts")
        age = 0.0
        if ts:
            age = time.time() - float(ts)
        return {"data": json.loads(cached_data), "age": age}
    return None


async def set_cached(redis_client: Redis, cache_key: str, data, ttl: int) -> None:
    """
    Сохраняет данные в кэш вместе с меткой времени.
    """
    serialized = json.dumps(data, default=str, ensure_ascii=False)
    await redis_client.setex(cache_key, ttl, serialized)
    await redis_client.setex(f"{cache_key}:ts", ttl, str(time.time()))


def cache_response(redis_client: Redis, cache_key_prefix: str, ttl: int | None = None):
    """
    Декоратор для кэширования результатов эндпоинтов в Redis.

    Args:
        redis_client: Асинхронный клиент Redis.
        cache_key_prefix: Префикс для ключей кэша (например, 'categories' или 'products').
        ttl: Время жизни кэша в секундах (по умолчанию из config).
    """
    if ttl is None:
        ttl = CACHE_TTL

    def decorator(func: Callable):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            # Формируем уникальный ключ кэша на основе аргументов
            cache_key = _build_cache_key(cache_key_prefix, args, kwargs)

            try:
                cached = await get_cached(redis_client, cache_key)
                if cached:
                    logger.info(
                        f"Cache HIT for key: {cache_key} (cached since {cached['age']:.2f}s ago)"
                    )
                    return cached["data"]
            except Exception as e:
                logger.warning(f"Redis cache read error for {cache_key}: {e}")

            # Если в кэше нет данных, вызываем функцию
            try:
                result = await func(*args, **kwargs)

                # Кэшируем результат (только если это не None)
                if result is not None:
                    try:
                        await set_cached(redis_client, cache_key, result, ttl)
                        logger.info(f"Cache SET for key: {cache_key}")
                    except Exception as e:
                        logger.warning(f"Redis cache write error for {cache_key}: {e}")

                return result
            except Exception as e:
                logger.error(f"Error in {func.__name__}: {e}")
                raise

        # Добавляем метод для инвалидации кэша
        async def invalidate_cache():
            await _invalidate_prefix(redis_client, cache_key_prefix)

        wrapper.invalidate_cache = invalidate_cache
        wrapper.cache_key_prefix = cache_key_prefix

        return wrapper

    return decorator


def _build_cache_key(prefix: str, args: tuple, kwargs: dict) -> str:
    """
    Формирует уникальный ключ кэша на основе префикса и аргументов функции.
    """
    parts = [prefix]

    # Добавляем позиционные аргументы (пропуская self, db, current_user, redis)
    skip_types = (type(None),)
    for arg in args:
        arg_str = str(arg)
        # Пропускаем объекты сессий и Redis
        if hasattr(arg, "__class__"):
            class_name = arg.__class__.__name__
            if class_name in ("AsyncSession", "Redis", "Pool"):
                continue
        parts.append(arg_str)

    # Добавляем именованные аргументы
    for key, value in sorted(kwargs.items()):
        # Пропускаем sensitive данные
        if key in ("db", "current_user", "redis", "background_tasks"):
            continue
        parts.append(f"{key}={value}")

    return f"cache:{':'.join(parts)}"


async def _invalidate_prefix(redis_client: Redis, prefix: str) -> None:
    """
    Инвалидирует все ключи кэша с указанным префиксом.
    """
    cache_prefix = f"cache:{prefix}:"
    try:
        cursor = 0
        while True:
            cursor, keys = await redis_client.scan(
                cursor=cursor, match=f"{cache_prefix}*", count=100
            )
            if keys:
                await redis_client.delete(*keys)
                logger.info(
                    f"Invalidated {len(keys)} cache keys with prefix: {cache_prefix}"
                )
            if cursor == 0:
                break
    except Exception as e:
        logger.warning(f"Redis cache invalidation error for prefix {prefix}: {e}")
