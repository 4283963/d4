import grpc
import os
import sys
import logging
from concurrent import futures
from typing import Callable

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "proto"))

import matching_pb2 as pb2
import matching_pb2_grpc as pb2_grpc

from .risk_analyzer import Trade, RiskAnalyzer
from .redis_client import RedisClient

logger = logging.getLogger(__name__)


class TradeConsumer:
    def __init__(
        self,
        risk_analyzer: RiskAnalyzer,
        redis_client: RedisClient,
        matching_engine_addr: str = None,
    ):
        self.risk_analyzer = risk_analyzer
        self.redis_client = redis_client
        self.matching_engine_addr = matching_engine_addr or os.getenv(
            "MATCHING_ENGINE_URL", "localhost:50051"
        )
        self.channel: grpc.Channel = None
        self.stub: pb2_grpc.MatchingEngineStub = None
        self._running = False

    def connect(self):
        try:
            self.channel = grpc.insecure_channel(
                self.matching_engine_addr,
                options=[
                    ("grpc.max_receive_message_length", 10 * 1024 * 1024),
                    ("grpc.max_send_message_length", 10 * 1024 * 1024),
                ],
            )
            self.stub = pb2_grpc.MatchingEngineStub(self.channel)
            logger.info(f"Connected to matching engine at {self.matching_engine_addr}")
            return True
        except Exception as e:
            logger.error(f"Failed to connect to matching engine: {e}")
            return False

    def consume_trades(self, symbol: str = "BTC_USDT"):
        if not self.stub:
            if not self.connect():
                logger.error("Cannot consume trades: no connection")
                return

        self._running = True
        logger.info(f"Starting trade consumer for {symbol}...")

        try:
            request = pb2.MarketDataRequest(symbol=symbol)
            trade_stream = self.stub.StreamTrades(request)

            for trade in trade_stream:
                if not self._running:
                    break
                self._process_trade(trade)

        except grpc.RpcError as e:
            logger.error(f"gRPC stream error: {e}")
        except Exception as e:
            logger.error(f"Trade consumption error: {e}")
        finally:
            self._running = False
            logger.info("Trade consumer stopped")

    def _process_trade(self, trade: pb2.Trade):
        trade_obj = Trade(
            trade_id=trade.trade_id,
            symbol=trade.symbol,
            price=trade.price,
            quantity=trade.quantity,
            buyer_order_id=trade.buyer_order_id,
            seller_order_id=trade.seller_order_id,
            timestamp=trade.timestamp,
            buyer_remaining=trade.buyer_remaining,
            seller_remaining=trade.seller_remaining,
        )

        self.risk_analyzer.add_trade(trade_obj)

        risk_assessment = self.risk_analyzer.detect_flash_loan_risk(trade.symbol)

        self.redis_client.set_trade(
            {
                "trade_id": trade_obj.trade_id,
                "symbol": trade_obj.symbol,
                "price": trade_obj.price,
                "quantity": trade_obj.quantity,
                "timestamp": trade_obj.timestamp_seconds,
            }
        )

        self.redis_client.set_risk_metrics(trade.symbol, risk_assessment)

        if risk_assessment["is_flash_loan_attack"]:
            logger.warning(
                f"FLASH LOAN ATTACK DETECTED for {trade.symbol}! "
                f"Risk score: {risk_assessment['risk_score']:.2f}"
            )
            self.redis_client.set_attack_alert(risk_assessment)

        market_summary = self.risk_analyzer.get_market_summary(trade.symbol)
        self.redis_client.set_market_summary(market_summary)

        self.redis_client.increment_counter("trades:processed:total")

    def start_background(self, symbol: str = "BTC_USDT"):
        import threading

        thread = threading.Thread(target=self.consume_trades, args=(symbol,), daemon=True)
        thread.start()
        return thread

    def stop(self):
        self._running = False
        if self.channel:
            self.channel.close()
