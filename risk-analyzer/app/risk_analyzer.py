from collections import deque
from datetime import datetime
from typing import List, Dict, Optional, Tuple
from threading import RLock
import logging
import math

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class Trade:
    __slots__ = (
        "trade_id",
        "symbol",
        "price",
        "quantity",
        "buyer_order_id",
        "seller_order_id",
        "timestamp",
        "buyer_remaining",
        "seller_remaining",
        "timestamp_seconds",
        "slippage_bps",
        "is_iceberg_trade",
        "iceberg_parent_order_id",
        "mid_price",
    )

    def __init__(
        self,
        trade_id: str,
        symbol: str,
        price: float,
        quantity: float,
        buyer_order_id: str,
        seller_order_id: str,
        timestamp: int,
        buyer_remaining: float,
        seller_remaining: float,
        slippage_bps: float = 0.0,
        is_iceberg_trade: bool = False,
        iceberg_parent_order_id: str = "",
        mid_price: float = 0.0,
    ):
        self.trade_id = trade_id
        self.symbol = symbol
        self.price = price
        self.quantity = quantity
        self.buyer_order_id = buyer_order_id
        self.seller_order_id = seller_order_id
        self.timestamp = timestamp
        self.buyer_remaining = buyer_remaining
        self.seller_remaining = seller_remaining
        self.timestamp_seconds = timestamp / 1e9
        self.slippage_bps = slippage_bps
        self.is_iceberg_trade = is_iceberg_trade
        self.iceberg_parent_order_id = iceberg_parent_order_id
        self.mid_price = mid_price


class SymbolMetrics:
    __slots__ = (
        "trades",
        "price_history",
        "total_buy_volume",
        "total_sell_volume",
        "trade_count",
        "price_high",
        "price_low",
        "price_sum",
        "log_price_prev",
        "sum_log_returns",
        "sum_sq_log_returns",
        "count_returns",
        "window_seconds",
        "iceberg_trades",
        "iceberg_volume",
        "slippage_sum",
        "slippage_count",
        "positive_slippage",
        "negative_slippage",
        "iceberg_slippage_sum",
        "iceberg_slippage_count",
        "slippage_history",
        "iceberg_orders",
        "last_mid_price",
    )

    def __init__(self, window_seconds: int):
        self.window_seconds = window_seconds
        self.trades: deque = deque()
        self.price_history: deque = deque()
        self.total_buy_volume: float = 0.0
        self.total_sell_volume: float = 0.0
        self.trade_count: int = 0
        self.price_high: float = float("-inf")
        self.price_low: float = float("inf")
        self.price_sum: float = 0.0
        self.log_price_prev: Optional[float] = None
        self.sum_log_returns: float = 0.0
        self.sum_sq_log_returns: float = 0.0
        self.count_returns: int = 0
        self.iceberg_trades: int = 0
        self.iceberg_volume: float = 0.0
        self.slippage_sum: float = 0.0
        self.slippage_count: int = 0
        self.positive_slippage: float = 0.0
        self.negative_slippage: float = 0.0
        self.iceberg_slippage_sum: float = 0.0
        self.iceberg_slippage_count: int = 0
        self.slippage_history: deque = deque()
        self.iceberg_orders: Dict[str, Dict] = {}
        self.last_mid_price: float = 0.0


class RiskAnalyzer:
    def __init__(self, window_seconds: int = 60):
        self.window_seconds = window_seconds
        self.metrics: Dict[str, SymbolMetrics] = {}
        self._lock = RLock()

    def _get_or_create_metrics(self, symbol: str) -> SymbolMetrics:
        if symbol not in self.metrics:
            self.metrics[symbol] = SymbolMetrics(self.window_seconds)
        return self.metrics[symbol]

    def _clean_old_data(self, symbol: str, current_time: float):
        m = self.metrics.get(symbol)
        if not m:
            return

        cutoff = current_time - self.window_seconds

        while m.trades and m.trades[0].timestamp_seconds < cutoff:
            old_trade = m.trades.popleft()
            if old_trade.buyer_remaining > 0:
                m.total_buy_volume -= old_trade.quantity
            else:
                m.total_sell_volume -= old_trade.quantity
            m.price_sum -= old_trade.price * old_trade.quantity
            m.trade_count -= 1

        while m.price_history and m.price_history[0][1] < cutoff:
            old_price, _ = m.price_history.popleft()
            if m.log_price_prev is not None and len(m.price_history) > 0:
                log_old = math.log(old_price) if old_price > 0 else 0
                next_price = m.price_history[0][0]
                log_next = math.log(next_price) if next_price > 0 else 0
                ret = log_next - log_old
                m.sum_log_returns -= ret
                m.sum_sq_log_returns -= ret * ret
                m.count_returns -= 1

        if m.trade_count == 0:
            m.price_high = float("-inf")
            m.price_low = float("inf")
            m.log_price_prev = None
        else:
            prices = [t.price for t in m.trades]
            m.price_high = max(prices)
            m.price_low = min(prices)
            if m.price_history:
                first_price = m.price_history[0][0]
                m.log_price_prev = math.log(first_price) if first_price > 0 else None

    def add_trade(self, trade: Trade):
        with self._lock:
            m = self._get_or_create_metrics(trade.symbol)

            m.trades.append(trade)
            m.price_history.append((trade.price, trade.timestamp_seconds))

            if trade.buyer_remaining > 0:
                m.total_buy_volume += trade.quantity
            else:
                m.total_sell_volume += trade.quantity

            m.trade_count += 1
            m.price_sum += trade.price * trade.quantity

            if trade.price > m.price_high:
                m.price_high = trade.price
            if trade.price < m.price_low:
                m.price_low = trade.price

            if m.log_price_prev is not None:
                log_current = math.log(trade.price) if trade.price > 0 else 0
                ret = log_current - m.log_price_prev
                m.sum_log_returns += ret
                m.sum_sq_log_returns += ret * ret
                m.count_returns += 1

            m.log_price_prev = math.log(trade.price) if trade.price > 0 else None

            if trade.mid_price > 0:
                m.last_mid_price = trade.mid_price

            if trade.slippage_bps != 0:
                m.slippage_sum += trade.slippage_bps
                m.slippage_count += 1
                m.slippage_history.append((trade.slippage_bps, trade.timestamp_seconds))
                if trade.slippage_bps > 0:
                    m.positive_slippage += trade.slippage_bps
                else:
                    m.negative_slippage += trade.slippage_bps

            if trade.is_iceberg_trade:
                m.iceberg_trades += 1
                m.iceberg_volume += trade.quantity
                if trade.slippage_bps != 0:
                    m.iceberg_slippage_sum += trade.slippage_bps
                    m.iceberg_slippage_count += 1

                if trade.iceberg_parent_order_id:
                    parent_id = trade.iceberg_parent_order_id
                    if parent_id not in m.iceberg_orders:
                        m.iceberg_orders[parent_id] = {
                            "parent_id": parent_id,
                            "total_volume": 0.0,
                            "trade_count": 0,
                            "avg_slippage": 0.0,
                            "total_slippage": 0.0,
                            "first_trade_ts": trade.timestamp_seconds,
                            "last_trade_ts": trade.timestamp_seconds,
                            "prices": [],
                        }
                    iceberg = m.iceberg_orders[parent_id]
                    iceberg["total_volume"] += trade.quantity
                    iceberg["trade_count"] += 1
                    iceberg["total_slippage"] += trade.slippage_bps
                    iceberg["avg_slippage"] = iceberg["total_slippage"] / iceberg["trade_count"]
                    iceberg["last_trade_ts"] = trade.timestamp_seconds
                    iceberg["prices"].append(trade.price)

            self._clean_old_data(trade.symbol, trade.timestamp_seconds)

    def calculate_volatility(self, symbol: str) -> Tuple[float, int]:
        with self._lock:
            m = self.metrics.get(symbol)
            if not m or m.count_returns < 2:
                return 0.0, m.count_returns if m else 0

            mean = m.sum_log_returns / m.count_returns
            variance = (m.sum_sq_log_returns / m.count_returns) - (mean * mean)
            if variance < 0:
                variance = 0
            std = math.sqrt(variance)
            volatility = std * math.sqrt(m.count_returns)

            return float(volatility), m.count_returns

    def calculate_ofi(self, symbol: str) -> Tuple[float, float, int]:
        with self._lock:
            m = self.metrics.get(symbol)
            if not m or m.trade_count == 0:
                return 0.0, 0.0, 0

            total_volume = m.total_buy_volume + m.total_sell_volume
            if total_volume == 0:
                return 0.0, 0.0, m.trade_count

            ofi = (m.total_buy_volume - m.total_sell_volume) / total_volume

            return float(ofi), float(total_volume), m.trade_count

    def calculate_rolling_ofi(self, symbol: str, window: int = 10) -> Tuple[float, List[float]]:
        with self._lock:
            m = self.metrics.get(symbol)
            if not m or m.trade_count == 0:
                return 0.0, []

            recent_trades = list(m.trades)[-window:] if len(m.trades) >= window else list(m.trades)

            if not recent_trades:
                return 0.0, []

            buy_vol = sum(t.quantity for t in recent_trades if t.buyer_remaining > 0)
            sell_vol = sum(t.quantity for t in recent_trades if t.buyer_remaining <= 0)
            total = buy_vol + sell_vol

            if total == 0:
                return 0.0, []

            avg_ofi = (buy_vol - sell_vol) / total

            recent_ofi = []
            cum_buy = 0.0
            cum_sell = 0.0
            for t in recent_trades:
                if t.buyer_remaining > 0:
                    cum_buy += t.quantity
                else:
                    cum_sell += t.quantity
                total_t = cum_buy + cum_sell
                if total_t > 0:
                    recent_ofi.append(float((cum_buy - cum_sell) / total_t))
                else:
                    recent_ofi.append(0.0)

            return float(avg_ofi), recent_ofi

    def detect_flash_loan_risk(
        self,
        symbol: str,
        ofi_threshold: float = 0.7,
        volatility_threshold: float = 0.05,
        volume_spike_threshold: float = 3.0,
    ) -> Dict:
        with self._lock:
            m = self.metrics.get(symbol)
            if not m or m.trade_count == 0:
                return {
                    "symbol": symbol,
                    "timestamp": datetime.now().isoformat(),
                    "risk_score": 0.0,
                    "is_flash_loan_attack": False,
                    "risk_factors": [],
                    "metrics": {
                        "ofi": 0.0,
                        "ofi_normalized": 0.0,
                        "average_ofi": 0.0,
                        "volatility": 0.0,
                        "total_volume": 0.0,
                        "trade_count": 0,
                        "price_points": 0,
                        "volume_spike": False,
                        "extreme_ofi": False,
                        "high_volatility": False,
                    },
                }

            ofi, total_volume, trade_count = self.calculate_ofi(symbol)
            volatility, price_points = self.calculate_volatility(symbol)
            avg_ofi, _ = self.calculate_rolling_ofi(symbol)

            volume_spike = False
            if len(m.trades) >= 20:
                all_trades = list(m.trades)
                recent = all_trades[-10:]
                older = all_trades[:-10]
                recent_vol = sum(t.quantity for t in recent) / 10
                older_vol = sum(t.quantity for t in older) / len(older) if older else 0
                if older_vol > 0 and recent_vol > volume_spike_threshold * older_vol:
                    volume_spike = True

            extreme_ofi = abs(ofi) > ofi_threshold
            high_volatility = volatility > volatility_threshold

            risk_score = 0.0
            risk_factors = []

            if extreme_ofi:
                risk_score += 0.4
                risk_factors.append(f"Extreme OFI: {ofi:.3f} (threshold: {ofi_threshold})")

            if high_volatility:
                risk_score += 0.3
                risk_factors.append(f"High volatility: {volatility:.4f} (threshold: {volatility_threshold})")

            if volume_spike:
                risk_score += 0.3
                risk_factors.append("Volume spike detected")

            is_attack = risk_score >= 0.7

            return {
                "symbol": symbol,
                "timestamp": datetime.now().isoformat(),
                "risk_score": risk_score,
                "is_flash_loan_attack": is_attack,
                "risk_factors": risk_factors,
                "metrics": {
                    "ofi": ofi,
                    "ofi_normalized": abs(ofi),
                    "average_ofi": avg_ofi,
                    "volatility": volatility,
                    "total_volume": total_volume,
                    "trade_count": trade_count,
                    "price_points": price_points,
                    "volume_spike": volume_spike,
                    "extreme_ofi": extreme_ofi,
                    "high_volatility": high_volatility,
                },
            }

    def get_market_summary(self, symbol: str) -> Dict:
        with self._lock:
            m = self.metrics.get(symbol)
            if not m or m.trade_count == 0:
                return {"symbol": symbol, "status": "no_data"}

            latest_price = m.trades[-1].price
            ofi, total_volume, trade_count = self.calculate_ofi(symbol)
            volatility, _ = self.calculate_volatility(symbol)
            avg_ofi, _ = self.calculate_rolling_ofi(symbol)

            price_avg = m.price_sum / total_volume if total_volume > 0 else latest_price

            return {
                "symbol": symbol,
                "latest_price": latest_price,
                "price_high": m.price_high if m.price_high != float("-inf") else latest_price,
                "price_low": m.price_low if m.price_low != float("inf") else latest_price,
                "price_avg": price_avg,
                "total_volume": total_volume,
                "trade_count": trade_count,
                "ofi": ofi,
                "average_ofi": avg_ofi,
                "volatility": volatility,
                "window_seconds": self.window_seconds,
                "timestamp": datetime.now().isoformat(),
            }

    def get_all_symbols(self) -> List[str]:
        with self._lock:
            return list(self.metrics.keys())

    def calculate_slippage(self, symbol: str) -> Dict:
        with self._lock:
            m = self.metrics.get(symbol)
            if not m or m.slippage_count == 0:
                return {
                    "symbol": symbol,
                    "avg_slippage_bps": 0.0,
                    "total_slippage_bps": 0.0,
                    "positive_slippage_bps": 0.0,
                    "negative_slippage_bps": 0.0,
                    "trade_count": 0,
                    "last_mid_price": m.last_mid_price if m else 0.0,
                }

            avg_slippage = m.slippage_sum / m.slippage_count
            return {
                "symbol": symbol,
                "avg_slippage_bps": float(avg_slippage),
                "total_slippage_bps": float(m.slippage_sum),
                "positive_slippage_bps": float(m.positive_slippage),
                "negative_slippage_bps": float(m.negative_slippage),
                "trade_count": m.slippage_count,
                "last_mid_price": float(m.last_mid_price),
            }

    def get_iceberg_analysis(self, symbol: str) -> Dict:
        with self._lock:
            m = self.metrics.get(symbol)
            if not m or m.iceberg_trades == 0:
                return {
                    "symbol": symbol,
                    "iceberg_trade_count": 0,
                    "iceberg_volume": 0.0,
                    "avg_iceberg_slippage_bps": 0.0,
                    "total_iceberg_slippage_bps": 0.0,
                    "active_iceberg_orders": [],
                    "iceberg_ratio": 0.0,
                }

            avg_iceberg_slippage = (
                m.iceberg_slippage_sum / m.iceberg_slippage_count
                if m.iceberg_slippage_count > 0
                else 0.0
            )
            total_volume = m.total_buy_volume + m.total_sell_volume
            iceberg_ratio = m.iceberg_volume / total_volume if total_volume > 0 else 0.0

            active_orders = []
            for parent_id, iceberg in m.iceberg_orders.items():
                active_orders.append({
                    "parent_id": parent_id,
                    "total_volume": float(iceberg["total_volume"]),
                    "trade_count": iceberg["trade_count"],
                    "avg_slippage_bps": float(iceberg["avg_slippage"]),
                    "total_slippage_bps": float(iceberg["total_slippage"]),
                    "duration_seconds": float(iceberg["last_trade_ts"] - iceberg["first_trade_ts"]),
                    "price_high": float(max(iceberg["prices"])),
                    "price_low": float(min(iceberg["prices"])),
                })

            return {
                "symbol": symbol,
                "iceberg_trade_count": m.iceberg_trades,
                "iceberg_volume": float(m.iceberg_volume),
                "avg_iceberg_slippage_bps": float(avg_iceberg_slippage),
                "total_iceberg_slippage_bps": float(m.iceberg_slippage_sum),
                "active_iceberg_orders": active_orders,
                "iceberg_ratio": float(iceberg_ratio),
            }

    def get_slippage_series(self, symbol: str, limit: int = 100) -> List[Dict]:
        with self._lock:
            m = self.metrics.get(symbol)
            if not m:
                return []

            history = list(m.slippage_history)
            if limit > 0:
                history = history[-limit:]

            return [
                {
                    "slippage_bps": float(s),
                    "timestamp": datetime.fromtimestamp(ts).isoformat(),
                }
                for s, ts in history
            ]

    def get_visualization_data(self, symbol: str) -> Dict:
        with self._lock:
            m = self.metrics.get(symbol)
            if not m or m.trade_count == 0:
                return {"symbol": symbol, "status": "no_data"}

            slippage = self.calculate_slippage(symbol)
            iceberg = self.get_iceberg_analysis(symbol)
            ofi, total_volume, trade_count = self.calculate_ofi(symbol)
            volatility, _ = self.calculate_volatility(symbol)
            avg_ofi, _ = self.calculate_rolling_ofi(symbol)

            latest_price = m.trades[-1].price
            price_avg = m.price_sum / total_volume if total_volume > 0 else latest_price

            trade_prices = []
            trade_volumes = []
            trade_timestamps = []
            for t in list(m.trades)[-50:]:
                trade_prices.append(float(t.price))
                trade_volumes.append(float(t.quantity))
                trade_timestamps.append(datetime.fromtimestamp(t.timestamp_seconds).isoformat())

            slippage_series = self.get_slippage_series(symbol, 50)

            return {
                "symbol": symbol,
                "timestamp": datetime.now().isoformat(),
                "price_data": {
                    "latest": float(latest_price),
                    "high": float(m.price_high) if m.price_high != float("-inf") else float(latest_price),
                    "low": float(m.price_low) if m.price_low != float("inf") else float(latest_price),
                    "avg": float(price_avg),
                    "mid_price": float(m.last_mid_price),
                    "prices": trade_prices,
                    "volumes": trade_volumes,
                    "timestamps": trade_timestamps,
                },
                "slippage_data": {
                    "avg_slippage_bps": slippage["avg_slippage_bps"],
                    "total_slippage_bps": slippage["total_slippage_bps"],
                    "positive_slippage_bps": slippage["positive_slippage_bps"],
                    "negative_slippage_bps": slippage["negative_slippage_bps"],
                    "slippage_series": slippage_series,
                },
                "iceberg_data": iceberg,
                "market_metrics": {
                    "total_volume": float(total_volume),
                    "trade_count": trade_count,
                    "ofi": float(ofi),
                    "average_ofi": float(avg_ofi),
                    "volatility": float(volatility),
                },
                "window_seconds": self.window_seconds,
            }

    def get_all_visualization_data(self) -> List[Dict]:
        with self._lock:
            symbols = self.get_all_symbols()
            return [self.get_visualization_data(symbol) for symbol in symbols]
