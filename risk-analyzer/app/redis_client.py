import redis
import json
import os
from datetime import datetime, timedelta
from typing import Dict, Optional, List
import logging

logger = logging.getLogger(__name__)


class RedisClient:
    def __init__(self, host: str = None, port: int = None, db: int = 0):
        self.host = host or os.getenv("REDIS_HOST", "localhost")
        self.port = port or int(os.getenv("REDIS_PORT", "6379"))
        self.db = db
        self.client: Optional[redis.Redis] = None
        self._connect()

    def _connect(self):
        try:
            self.client = redis.Redis(
                host=self.host,
                port=self.port,
                db=self.db,
                decode_responses=True,
                socket_timeout=5,
                socket_connect_timeout=5,
            )
            self.client.ping()
            logger.info(f"Connected to Redis at {self.host}:{self.port}")
        except Exception as e:
            logger.warning(f"Failed to connect to Redis: {e}. Running without cache.")
            self.client = None

    def is_connected(self) -> bool:
        return self.client is not None

    def set_risk_metrics(self, symbol: str, metrics: Dict, ttl_seconds: int = 300):
        if not self.is_connected():
            return

        key = f"risk:metrics:{symbol}"
        try:
            self.client.setex(key, ttl_seconds, json.dumps(metrics))
        except Exception as e:
            logger.error(f"Failed to set risk metrics for {symbol}: {e}")

    def get_risk_metrics(self, symbol: str) -> Optional[Dict]:
        if not self.is_connected():
            return None

        key = f"risk:metrics:{symbol}"
        try:
            data = self.client.get(key)
            return json.loads(data) if data else None
        except Exception as e:
            logger.error(f"Failed to get risk metrics for {symbol}: {e}")
            return None

    def set_attack_alert(self, alert: Dict, ttl_seconds: int = 3600):
        if not self.is_connected():
            return

        key = f"risk:alert:{alert['symbol']}:{datetime.now().timestamp()}"
        try:
            self.client.setex(key, ttl_seconds, json.dumps(alert))
            self.client.lpush("risk:alerts:recent", json.dumps(alert))
            self.client.ltrim("risk:alerts:recent", 0, 99)
        except Exception as e:
            logger.error(f"Failed to set attack alert: {e}")

    def get_recent_alerts(self, limit: int = 10) -> List[Dict]:
        if not self.is_connected():
            return []

        try:
            alerts = self.client.lrange("risk:alerts:recent", 0, limit - 1)
            return [json.loads(a) for a in alerts]
        except Exception as e:
            logger.error(f"Failed to get recent alerts: {e}")
            return []

    def set_trade(self, trade: Dict, ttl_seconds: int = 600):
        if not self.is_connected():
            return

        key = f"trade:{trade['symbol']}:{trade['trade_id']}"
        try:
            self.client.setex(key, ttl_seconds, json.dumps(trade))
            self.client.lpush(f"trades:{trade['symbol']}:recent", json.dumps(trade))
            self.client.ltrim(f"trades:{trade['symbol']}:recent", 0, 999)
        except Exception as e:
            logger.error(f"Failed to cache trade: {e}")

    def get_recent_trades(self, symbol: str, limit: int = 100) -> List[Dict]:
        if not self.is_connected():
            return []

        try:
            trades = self.client.lrange(f"trades:{symbol}:recent", 0, limit - 1)
            return [json.loads(t) for t in trades]
        except Exception as e:
            logger.error(f"Failed to get recent trades: {e}")
            return []

    def set_market_summary(self, summary: Dict, ttl_seconds: int = 60):
        if not self.is_connected():
            return

        key = f"market:summary:{summary['symbol']}"
        try:
            self.client.setex(key, ttl_seconds, json.dumps(summary))
        except Exception as e:
            logger.error(f"Failed to set market summary: {e}")

    def get_market_summary(self, symbol: str) -> Optional[Dict]:
        if not self.is_connected():
            return None

        key = f"market:summary:{symbol}"
        try:
            data = self.client.get(key)
            return json.loads(data) if data else None
        except Exception as e:
            logger.error(f"Failed to get market summary: {e}")
            return None

    def increment_counter(self, metric_name: str) -> int:
        if not self.is_connected():
            return 0

        try:
            return self.client.incr(metric_name)
        except Exception as e:
            logger.error(f"Failed to increment counter: {e}")
            return 0
