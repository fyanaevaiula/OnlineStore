import os

from dotenv import load_dotenv

load_dotenv()
SECRET_KEY = os.getenv("SECRET_KEY")
ALGORITHM = "HS256"
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
CACHE_TTL = int(os.getenv("CACHE_TTL", 300))  # 5 минут по умолчанию

# Настройки синхронизации остатков
STOCK_SYNC_INTERVAL = int(os.getenv("STOCK_SYNC_INTERVAL", 60))  # секунд
STOCK_SYNC_CHANNEL = os.getenv("STOCK_SYNC_CHANNEL", "stock:sync")  # Redis pub/sub канал
