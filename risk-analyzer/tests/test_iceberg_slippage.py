import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import time
import pytest
from app.risk_analyzer import RiskAnalyzer, Trade


def test_iceberg_order_tracking():
    analyzer = RiskAnalyzer(window_seconds=60)
    parent_id = "iceberg-parent-001"

    for i in range(5):
        trade = Trade(
            trade_id=f"trade-{i}",
            symbol="BTC_USDT",
            price=45000.0 + i * 10,
            quantity=1.0,
            buyer_order_id=f"child-{i}",
            seller_order_id="seller-001",
            timestamp=int(time.time() * 1e9),
            buyer_remaining=0,
            seller_remaining=10 - i - 1,
            slippage_bps=2.5 + i * 0.5,
            is_iceberg_trade=True,
            iceberg_parent_order_id=parent_id,
            mid_price=45000.0,
        )
        analyzer.add_trade(trade)

    iceberg = analyzer.get_iceberg_analysis("BTC_USDT")

    assert iceberg["iceberg_trade_count"] == 5
    assert iceberg["iceberg_volume"] == 5.0
    assert len(iceberg["active_iceberg_orders"]) == 1
    assert iceberg["active_iceberg_orders"][0]["parent_id"] == parent_id
    assert iceberg["active_iceberg_orders"][0]["total_volume"] == 5.0
    assert iceberg["active_iceberg_orders"][0]["trade_count"] == 5
    assert iceberg["iceberg_ratio"] == 1.0


def test_slippage_calculation():
    analyzer = RiskAnalyzer(window_seconds=60)

    trades = [
        ("t1", 45000.0, 1.0, 5.0),
        ("t2", 45010.0, 2.0, 8.0),
        ("t3", 44990.0, 1.5, -3.0),
        ("t4", 45005.0, 0.5, 2.0),
    ]

    for tid, price, qty, slippage in trades:
        trade = Trade(
            trade_id=tid,
            symbol="ETH_USDT",
            price=price,
            quantity=qty,
            buyer_order_id="buyer-1",
            seller_order_id="seller-1",
            timestamp=int(time.time() * 1e9),
            buyer_remaining=0,
            seller_remaining=0,
            slippage_bps=slippage,
            is_iceberg_trade=False,
            mid_price=45000.0,
        )
        analyzer.add_trade(trade)

    slippage_data = analyzer.calculate_slippage("ETH_USDT")

    assert slippage_data["trade_count"] == 4
    assert abs(slippage_data["avg_slippage_bps"] - (5.0 + 8.0 - 3.0 + 2.0) / 4) < 0.001
    assert slippage_data["total_slippage_bps"] == 12.0
    assert slippage_data["positive_slippage_bps"] == 15.0
    assert slippage_data["negative_slippage_bps"] == -3.0


def test_iceberg_slippage_separation():
    analyzer = RiskAnalyzer(window_seconds=60)

    for i in range(3):
        trade = Trade(
            trade_id=f"normal-{i}",
            symbol="SOL_USDT",
            price=100.0 + i,
            quantity=1.0,
            buyer_order_id=f"buyer-{i}",
            seller_order_id=f"seller-{i}",
            timestamp=int(time.time() * 1e9),
            buyer_remaining=0,
            seller_remaining=0,
            slippage_bps=1.0,
            is_iceberg_trade=False,
            mid_price=100.0,
        )
        analyzer.add_trade(trade)

    for i in range(2):
        trade = Trade(
            trade_id=f"ice-{i}",
            symbol="SOL_USDT",
            price=100.5 + i * 0.5,
            quantity=2.0,
            buyer_order_id=f"ice-child-{i}",
            seller_order_id="seller-x",
            timestamp=int(time.time() * 1e9),
            buyer_remaining=0,
            seller_remaining=0,
            slippage_bps=5.0,
            is_iceberg_trade=True,
            iceberg_parent_order_id="parent-001",
            mid_price=100.0,
        )
        analyzer.add_trade(trade)

    iceberg = analyzer.get_iceberg_analysis("SOL_USDT")
    slippage = analyzer.calculate_slippage("SOL_USDT")

    assert iceberg["iceberg_trade_count"] == 2
    assert iceberg["iceberg_volume"] == 4.0
    assert iceberg["avg_iceberg_slippage_bps"] == 5.0
    assert iceberg["iceberg_ratio"] == 4.0 / 7.0

    assert slippage["trade_count"] == 5
    assert slippage["avg_slippage_bps"] == (3.0 + 10.0) / 5


def test_slippage_series():
    analyzer = RiskAnalyzer(window_seconds=60)

    for i in range(10):
        trade = Trade(
            trade_id=f"t-{i}",
            symbol="BTC_USDT",
            price=45000.0 + i,
            quantity=0.1,
            buyer_order_id="b-1",
            seller_order_id="s-1",
            timestamp=int(time.time() * 1e9),
            buyer_remaining=0,
            seller_remaining=0,
            slippage_bps=float(i),
            is_iceberg_trade=False,
            mid_price=45000.0,
        )
        analyzer.add_trade(trade)

    series = analyzer.get_slippage_series("BTC_USDT", limit=5)
    assert len(series) == 5
    assert series[0]["slippage_bps"] == 5.0
    assert series[-1]["slippage_bps"] == 9.0


def test_visualization_data():
    analyzer = RiskAnalyzer(window_seconds=60)

    for i in range(5):
        trade = Trade(
            trade_id=f"viz-{i}",
            symbol="BTC_USDT",
            price=45000.0 + i * 100,
            quantity=1.0,
            buyer_order_id="b-1",
            seller_order_id="s-1",
            timestamp=int(time.time() * 1e9),
            buyer_remaining=0 if i % 2 == 0 else 1,
            seller_remaining=1 if i % 2 == 0 else 0,
            slippage_bps=2.0,
            is_iceberg_trade=i >= 3,
            iceberg_parent_order_id="parent-viz" if i >= 3 else "",
            mid_price=45200.0,
        )
        analyzer.add_trade(trade)

    viz = analyzer.get_visualization_data("BTC_USDT")

    assert viz["symbol"] == "BTC_USDT"
    assert "price_data" in viz
    assert "slippage_data" in viz
    assert "iceberg_data" in viz
    assert "market_metrics" in viz

    assert len(viz["price_data"]["prices"]) == 5
    assert viz["slippage_data"]["avg_slippage_bps"] == 2.0
    assert viz["iceberg_data"]["iceberg_trade_count"] == 2
    assert viz["market_metrics"]["trade_count"] == 5


def test_multiple_iceberg_parents():
    analyzer = RiskAnalyzer(window_seconds=60)

    for parent in ["parent-a", "parent-b"]:
        for i in range(3):
            trade = Trade(
                trade_id=f"{parent}-{i}",
                symbol="BTC_USDT",
                price=45000.0,
                quantity=1.0,
                buyer_order_id=f"{parent}-child-{i}",
                seller_order_id="seller",
                timestamp=int(time.time() * 1e9),
                buyer_remaining=0,
                seller_remaining=0,
                slippage_bps=3.0,
                is_iceberg_trade=True,
                iceberg_parent_order_id=parent,
                mid_price=45000.0,
            )
            analyzer.add_trade(trade)

    iceberg = analyzer.get_iceberg_analysis("BTC_USDT")

    assert iceberg["iceberg_trade_count"] == 6
    assert iceberg["iceberg_volume"] == 6.0
    assert len(iceberg["active_iceberg_orders"]) == 2

    parent_ids = [o["parent_id"] for o in iceberg["active_iceberg_orders"]]
    assert "parent-a" in parent_ids
    assert "parent-b" in parent_ids


def test_no_data_handling():
    analyzer = RiskAnalyzer(window_seconds=60)

    slippage = analyzer.calculate_slippage("UNKNOWN")
    assert slippage["avg_slippage_bps"] == 0.0
    assert slippage["trade_count"] == 0

    iceberg = analyzer.get_iceberg_analysis("UNKNOWN")
    assert iceberg["iceberg_trade_count"] == 0
    assert iceberg["iceberg_volume"] == 0.0

    viz = analyzer.get_visualization_data("UNKNOWN")
    assert viz["status"] == "no_data"


if __name__ == "__main__":
    test_iceberg_order_tracking()
    print("✓ test_iceberg_order_tracking passed")

    test_slippage_calculation()
    print("✓ test_slippage_calculation passed")

    test_iceberg_slippage_separation()
    print("✓ test_iceberg_slippage_separation passed")

    test_slippage_series()
    print("✓ test_slippage_series passed")

    test_visualization_data()
    print("✓ test_visualization_data passed")

    test_multiple_iceberg_parents()
    print("✓ test_multiple_iceberg_parents passed")

    test_no_data_handling()
    print("✓ test_no_data_handling passed")

    print("\n🎉 All iceberg & slippage tests passed!")
