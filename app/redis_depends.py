import redis.asyncio as aioredis

from app.config import REDIS_URL

redis_client: aioredis.Redis | None = None


async def get_redis() -> aioredis.Redis:
    """
    Зависимость для получения асинхронного клиента Redis.
    """
    global redis_client
    if redis_client is None:
        redis_client = aioredis.from_url(
            REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
        )
    return redis_client


async def close_redis() -> None:
    """
    Закрывает соединение с Redis.
    """
    global redis_client
    if redis_client:
        await redis_client.close()
