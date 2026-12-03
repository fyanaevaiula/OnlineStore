"""
Background stock synchronization module.

Architecture:
  1. Redis Pub/Sub - on every stock change, an event is published.
     A background listener in a separate thread subscribes to the channel
     and updates cache and related DB data.
  2. Periodic sync (Celery Beat) - runs every
     STOCK_SYNC_INTERVAL seconds as a fallback for missed
     pub/sub events.
"""

from __future__ import annotations

import asyncio
import json
import threading
from typing import Any

from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.config import REDIS_URL, STOCK_SYNC_CHANNEL, STOCK_SYNC_INTERVAL
from app.database import Base
from app.models.products import Product as ProductModel

# ---------------------------------------------------------------------------
# Separate async engine for background sync tasks
# ---------------------------------------------------------------------------

_sync_engine = create_async_engine(
    "sqlite+aiosqlite:///data/ecommerce.db",
    echo=False,
)
_sync_session = sessionmaker(
    _sync_engine, class_=AsyncSession, expire_on_commit=False
)

# ---------------------------------------------------------------------------
# Global listener state
# ---------------------------------------------------------------------------

_pubsub: Any = None
_listener_thread: threading.Thread | None = None
_stop_event = threading.Event()


# ---------------------------------------------------------------------------
# Event publishing
# ---------------------------------------------------------------------------


def publish_stock_update(product_id: int, old_stock: int, new_stock: int) -> None:
    """
    Publishes a stock change event to Redis.

    Uses a separate connection to not block the main
    Redis client used for caching.
    """
    import redis

    event = {
        "product_id": product_id,
        "old_stock": old_stock,
        "new_stock": new_stock,
    }
    try:
        client = redis.from_url(REDIS_URL, encoding="utf-8", decode_responses=True)
        client.publish(STOCK_SYNC_CHANNEL, json.dumps(event))
        client.close()
        logger.info(
            f"Stock update published: product={product_id} "
            f"stock {old_stock} -> {new_stock}"
        )
    except Exception as exc:
        logger.warning(f"Failed to publish stock update: {exc}")


# ---------------------------------------------------------------------------
# Async sync for a single product
# ---------------------------------------------------------------------------


async def _sync_product_stock(product_id: int, new_stock: int) -> None:
    """
    Syncs the stock for a specific product:
      1. Checks the actual value in the DB.
      2. Invalidates Redis cache.
    """
    db: AsyncSession = _sync_session()
    try:
        product = await db.execute(
            select(ProductModel).where(
                ProductModel.id == product_id, ProductModel.is_active == True
            )
        )
        product = product.scalar_one_or_none()

        if product is None:
            logger.warning(f"Product {product_id} not found during sync")
            return

        if product.stock != new_stock:
            logger.info(
                f"Stock mismatch for product {product_id}: "
                f"DB={product.stock}, expected={new_stock}. Updating..."
            )
            product.stock = new_stock
            await db.commit()
            logger.info(f"Product {product_id} stock synced to {new_stock}")
        else:
            logger.debug(
                f"Product {product_id} stock already in sync: {new_stock}"
            )

        # Cache invalidation for the product
        import redis.asyncio as aioredis

        cache_client = aioredis.from_url(
            REDIS_URL, encoding="utf-8", decode_responses=True
        )
        await cache_client.delete(f"cache:products:detail:{product_id}")
        await cache_client.close()
        logger.debug(f"Cache invalidated for product {product_id}")

    except Exception as exc:
        await db.rollback()
        logger.error(f"Error syncing product {product_id}: {exc}", exc_info=True)
    finally:
        await db.close()


# ---------------------------------------------------------------------------
# Processing a single event from the channel
# ---------------------------------------------------------------------------


def _handle_stock_event(message: dict[str, Any]) -> None:
    """
    Processes a single stock.update event from Redis pub/sub.
    Runs async sync in a new event loop.
    """
    product_id = message.get("product_id")
    new_stock = message.get("new_stock")

    if product_id is None or new_stock is None:
        logger.warning(f"Invalid stock event: {message}")
        return

    logger.info(f"Received stock update event: product={product_id}, stock={new_stock}")

    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(_sync_product_stock(product_id, new_stock))
    finally:
        loop.close()


# ---------------------------------------------------------------------------
# Background listener (separate thread)
# ---------------------------------------------------------------------------


def _listener_loop() -> None:
    """
    Redis pub/sub listener loop in a separate thread.
    """
    import redis

    global _pubsub

    logger.info("Stock sync listener started")

    while not _stop_event.is_set():
        try:
            client = redis.from_url(
                REDIS_URL, encoding="utf-8", decode_responses=True
            )
            _pubsub = client.pubsub()
            _pubsub.subscribe(STOCK_SYNC_CHANNEL)

            logger.info(
                f"Subscribed to Redis channel: {STOCK_SYNC_CHANNEL}"
            )

            while not _stop_event.is_set():
                message = _pubsub.get_message(
                    ignore_subscribe_messages=True, timeout=1.0
                )
                if message and message["type"] == "message":
                    try:
                        data = json.loads(message["data"])
                        _handle_stock_event(data)
                    except json.JSONDecodeError:
                        logger.warning(
                            f"Invalid JSON in stock sync channel: {message['data']}"
                        )

            _pubsub.unsubscribe(STOCK_SYNC_CHANNEL)
            logger.info(f"Unsubscribed from {STOCK_SYNC_CHANNEL}")

        except Exception as exc:
            if not _stop_event.is_set():
                logger.error(
                    f"Stock sync listener error: {exc}. "
                    f"Reconnecting in {STOCK_SYNC_INTERVAL}s..."
                )
                _stop_event.wait(STOCK_SYNC_INTERVAL)

    if _pubsub:
        try:
            _pubsub.unsubscribe()
            _pubsub.close()
        except Exception:
            pass

    logger.info("Stock sync listener stopped")


def start_stock_sync_listener() -> None:
    """
    Starts the background thread listener for Redis pub/sub channel.
    Called on app startup.
    """
    global _listener_thread

    if _listener_thread and _listener_thread.is_alive():
        logger.warning("Stock sync listener is already running")
        return

    _stop_event.clear()
    _listener_thread = threading.Thread(
        target=_listener_loop,
        name="stock-sync-listener",
        daemon=True,
    )
    _listener_thread.start()
    logger.info("Stock sync listener thread started")


def stop_stock_sync_listener() -> None:
    """
    Stops the background listener thread.
    Called on app shutdown.
    """
    global _listener_thread

    _stop_event.set()

    if _listener_thread and _listener_thread.is_alive():
        _listener_thread.join(timeout=5.0)
        logger.info("Stock sync listener thread stopped")
    else:
        logger.info("Stock sync listener was not running")


# ---------------------------------------------------------------------------
# Periodic sync (Celery Beat task)
# ---------------------------------------------------------------------------


def periodic_stock_sync() -> None:
    """
    Periodically checks and syncs stock for ALL products.
    Runs via Celery Beat every STOCK_SYNC_INTERVAL seconds.
    This is a fallback for missed pub/sub events.
    """
    logger.info("Starting periodic stock sync (Celery Beat)")

    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(_periodic_sync_all())
    finally:
        loop.close()


async def _periodic_sync_all() -> None:
    """
    Async part of periodic sync:
    checks all active products and invalidates their cache.
    """
    db: AsyncSession = _sync_session()
    try:
        result = await db.execute(
            select(ProductModel).where(ProductModel.is_active == True)
        )
        products = result.scalars().all()

        if not products:
            logger.info("No active products found for periodic sync")
            return

        import redis.asyncio as aioredis

        cache_client = aioredis.from_url(
            REDIS_URL, encoding="utf-8", decode_responses=True
        )

        invalidated = 0
        for product in products:
            # Invalidate cache for a specific product
            await cache_client.delete(f"cache:products:detail:{product.id}")
            invalidated += 1

        # Invalidate product lists
        cursor = 0
        while True:
            cursor, keys = await cache_client.scan(
                cursor=cursor, match="cache:products:page=*", count=100
            )
            if keys:
                await cache_client.delete(*keys)
            if cursor == 0:
                break

        await cache_client.close()

        logger.info(
            f"Periodic stock sync completed: invalidated cache for {invalidated} products"
        )

    except Exception as exc:
        logger.error(f"Error in periodic stock sync: {exc}", exc_info=True)
    finally:
        await db.close()
