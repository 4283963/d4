import os
import logging
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from typing import List, Dict, Optional

from .risk_analyzer import RiskAnalyzer, Trade
from .redis_client import RedisClient
from .grpc_consumer import TradeConsumer
from .dashboard import router as dashboard_router

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Risk Analyzer API",
    description="Real-time market risk analysis with OFI and volatility metrics",
    version="1.1.0",
)

app.include_router(dashboard_router, prefix="")

risk_analyzer = RiskAnalyzer(window_seconds=60)
redis_client = RedisClient()
trade_consumer = TradeConsumer(risk_analyzer, redis_client)


class TradeRequest(BaseModel):
    trade_id: str
    symbol: str
    price: float
    quantity: float
    buyer_order_id: str
    seller_order_id: str
    timestamp: int
    buyer_remaining: float
    seller_remaining: float
    slippage_bps: float = 0.0
    is_iceberg_trade: bool = False
    iceberg_parent_order_id: str = ""
    mid_price: float = 0.0


@app.on_event("startup")
async def startup_event():
    logger.info("Starting Risk Analyzer service...")
    if os.getenv("AUTO_CONSUME", "true").lower() == "true":
        symbol = os.getenv("DEFAULT_SYMBOL", "BTC_USDT")
        trade_consumer.start_background(symbol=symbol)
        logger.info(f"Auto-consuming trades for symbol: {symbol}")


@app.on_event("shutdown")
async def shutdown_event():
    logger.info("Shutting down Risk Analyzer service...")
    trade_consumer.stop()


@app.get("/")
async def root():
    return {
        "service": "Risk Analyzer",
        "status": "running",
        "version": "1.0.0",
        "symbols_monitored": risk_analyzer.get_all_symbols(),
    }


@app.post("/trades")
async def submit_trade(trade: TradeRequest):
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
        slippage_bps=trade.slippage_bps,
        is_iceberg_trade=trade.is_iceberg_trade,
        iceberg_parent_order_id=trade.iceberg_parent_order_id,
        mid_price=trade.mid_price,
    )

    risk_analyzer.add_trade(trade_obj)

    risk_assessment = risk_analyzer.detect_flash_loan_risk(trade.symbol)

    if risk_assessment["is_flash_loan_attack"]:
        logger.warning(
            f"FLASH LOAN ATTACK DETECTED for {trade.symbol}! "
            f"Risk score: {risk_assessment['risk_score']:.2f}"
        )
        redis_client.set_attack_alert(risk_assessment)

    redis_client.set_trade(trade.dict())
    redis_client.set_risk_metrics(trade.symbol, risk_assessment)

    return {
        "status": "processed",
        "trade_id": trade.trade_id,
        "risk_assessment": risk_assessment,
    }


@app.get("/slippage/{symbol}")
async def get_slippage_metrics(symbol: str):
    slippage = risk_analyzer.calculate_slippage(symbol)
    if slippage["trade_count"] == 0:
        raise HTTPException(status_code=404, detail=f"No slippage data for symbol {symbol}")
    return slippage


@app.get("/iceberg/{symbol}")
async def get_iceberg_analysis(symbol: str):
    iceberg = risk_analyzer.get_iceberg_analysis(symbol)
    if iceberg["iceberg_trade_count"] == 0:
        return {"symbol": symbol, "status": "no_iceberg_data", **iceberg}
    return iceberg


@app.get("/visualize/{symbol}")
async def get_visualization_data(symbol: str):
    viz_data = risk_analyzer.get_visualization_data(symbol)
    if viz_data.get("status") == "no_data":
        raise HTTPException(status_code=404, detail=f"No data for symbol {symbol}")
    return viz_data


@app.get("/visualize")
async def get_all_visualization_data():
    return risk_analyzer.get_all_visualization_data()


@app.get("/slippage-series/{symbol}")
async def get_slippage_series(symbol: str, limit: int = 100):
    series = risk_analyzer.get_slippage_series(symbol, limit=limit)
    return {"symbol": symbol, "series": series, "count": len(series)}


@app.get("/risk/{symbol}")
async def get_risk_metrics(symbol: str):
    cached = redis_client.get_risk_metrics(symbol)
    if cached:
        return cached

    risk_assessment = risk_analyzer.detect_flash_loan_risk(symbol)
    if risk_assessment["metrics"]["trade_count"] == 0:
        raise HTTPException(status_code=404, detail=f"No data for symbol {symbol}")

    redis_client.set_risk_metrics(symbol, risk_assessment)
    return risk_assessment


@app.get("/market/{symbol}")
async def get_market_summary(symbol: str):
    cached = redis_client.get_market_summary(symbol)
    if cached:
        return cached

    summary = risk_analyzer.get_market_summary(symbol)
    if summary.get("status") == "no_data":
        raise HTTPException(status_code=404, detail=f"No data for symbol {symbol}")

    redis_client.set_market_summary(summary)
    return summary


@app.get("/alerts")
async def get_recent_alerts(limit: int = 10):
    alerts = redis_client.get_recent_alerts(limit=limit)
    return {"alerts": alerts, "count": len(alerts)}


@app.get("/trades/{symbol}")
async def get_recent_trades(symbol: str, limit: int = 100):
    trades = redis_client.get_recent_trades(symbol, limit=limit)
    return {"symbol": symbol, "trades": trades, "count": len(trades)}


@app.get("/metrics/{symbol}")
async def get_detailed_metrics(symbol: str):
    ofi, total_volume, trade_count = risk_analyzer.calculate_ofi(symbol)
    volatility, price_points = risk_analyzer.calculate_volatility(symbol)
    avg_ofi, recent_ofi = risk_analyzer.calculate_rolling_ofi(symbol)

    return {
        "symbol": symbol,
        "order_flow_imbalance": ofi,
        "order_flow_imbalance_abs": abs(ofi),
        "rolling_avg_ofi": avg_ofi,
        "recent_ofi_values": recent_ofi,
        "volatility": volatility,
        "total_volume": total_volume,
        "trade_count": trade_count,
        "price_points": price_points,
    }


@app.post("/consume/{symbol}")
async def start_consuming(symbol: str, background_tasks: BackgroundTasks):
    background_tasks.add_task(trade_consumer.consume_trades, symbol=symbol)
    return {"status": "started", "symbol": symbol}


@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "redis_connected": redis_client.is_connected(),
        "symbols": risk_analyzer.get_all_symbols(),
    }
