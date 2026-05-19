import sys
import os
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.risk_analyzer import RiskAnalyzer, Trade


class TestRiskAnalyzer(unittest.TestCase):
    def setUp(self):
        self.analyzer = RiskAnalyzer(window_seconds=60)
        self.symbol = "BTC_USDT"
        self.base_time = int(time.time() * 1e9)

    def _create_trade(self, price, quantity, buyer_remaining=1.0, seller_remaining=0.0, offset=0):
        return Trade(
            trade_id=f"trade_{offset}",
            symbol=self.symbol,
            price=price,
            quantity=quantity,
            buyer_order_id=f"buy_{offset}",
            seller_order_id=f"sell_{offset}",
            timestamp=self.base_time + offset * 1000,
            buyer_remaining=buyer_remaining,
            seller_remaining=seller_remaining,
        )

    def test_add_trade(self):
        trade = self._create_trade(45000, 1.0)
        self.analyzer.add_trade(trade)

        self.assertIn(self.symbol, self.analyzer.metrics)
        self.assertEqual(len(self.analyzer.metrics[self.symbol].trades), 1)

    def test_calculate_volatility_no_data(self):
        volatility, count = self.analyzer.calculate_volatility(self.symbol)
        self.assertEqual(volatility, 0.0)
        self.assertEqual(count, 0)

    def test_calculate_volatility(self):
        for i in range(10):
            price = 45000 + i * 10
            buyer_remaining = 1.0 if i % 2 == 0 else 0.0
            trade = self._create_trade(price, 1.0, buyer_remaining=buyer_remaining, offset=i)
            self.analyzer.add_trade(trade)

        volatility, count = self.analyzer.calculate_volatility(self.symbol)
        self.assertGreater(volatility, 0)
        self.assertEqual(count, 9)

    def test_calculate_ofi(self):
        for i in range(5):
            trade = self._create_trade(45000, 1.0, buyer_remaining=1.0, offset=i)
            self.analyzer.add_trade(trade)

        for i in range(5, 10):
            trade = self._create_trade(45000, 1.0, buyer_remaining=0.0, offset=i)
            self.analyzer.add_trade(trade)

        ofi, volume, count = self.analyzer.calculate_ofi(self.symbol)
        self.assertEqual(volume, 10.0)
        self.assertEqual(count, 10)
        self.assertAlmostEqual(ofi, 0.0)

    def test_calculate_ofi_buy_imbalance(self):
        for i in range(8):
            trade = self._create_trade(45000, 1.0, buyer_remaining=1.0, offset=i)
            self.analyzer.add_trade(trade)

        for i in range(8, 10):
            trade = self._create_trade(45000, 1.0, buyer_remaining=0.0, offset=i)
            self.analyzer.add_trade(trade)

        ofi, _, _ = self.analyzer.calculate_ofi(self.symbol)
        self.assertGreater(ofi, 0)
        self.assertAlmostEqual(ofi, 0.6)

    def test_detect_flash_loan_risk_no_data(self):
        result = self.analyzer.detect_flash_loan_risk(self.symbol)
        self.assertEqual(result["risk_score"], 0.0)
        self.assertFalse(result["is_flash_loan_attack"])

    def test_detect_flash_loan_risk_extreme_ofi(self):
        for i in range(20):
            trade = self._create_trade(45000 + i, 10.0, buyer_remaining=1.0, offset=i)
            self.analyzer.add_trade(trade)

        result = self.analyzer.detect_flash_loan_risk(
            self.symbol,
            ofi_threshold=0.7,
            volatility_threshold=0.05,
        )

        self.assertGreater(result["risk_score"], 0)
        self.assertIn("Extreme OFI", str(result["risk_factors"]))

    def test_detect_flash_loan_risk_high_volatility(self):
        base_price = 45000
        for i in range(20):
            price = base_price * (1 + (-1) ** i * 0.05)
            buyer_remaining = 1.0 if i % 2 == 0 else 0.0
            trade = self._create_trade(price, 1.0, buyer_remaining=buyer_remaining, offset=i)
            self.analyzer.add_trade(trade)

        result = self.analyzer.detect_flash_loan_risk(
            self.symbol,
            ofi_threshold=0.9,
            volatility_threshold=0.01,
        )

        volatility = result["metrics"]["volatility"]
        self.assertGreater(volatility, 0)

    def test_market_summary(self):
        for i in range(5):
            price = 45000 + i * 100
            trade = self._create_trade(price, 1.0, buyer_remaining=1.0, offset=i)
            self.analyzer.add_trade(trade)

        summary = self.analyzer.get_market_summary(self.symbol)
        self.assertEqual(summary["symbol"], self.symbol)
        self.assertEqual(summary["latest_price"], 45400)
        self.assertEqual(summary["price_high"], 45400)
        self.assertEqual(summary["price_low"], 45000)
        self.assertEqual(summary["total_volume"], 5.0)
        self.assertEqual(summary["trade_count"], 5)

    def test_market_summary_no_data(self):
        summary = self.analyzer.get_market_summary("UNKNOWN")
        self.assertEqual(summary["status"], "no_data")

    def test_get_all_symbols(self):
        self.assertEqual(len(self.analyzer.get_all_symbols()), 0)

        trade = self._create_trade(45000, 1.0)
        self.analyzer.add_trade(trade)

        symbols = self.analyzer.get_all_symbols()
        self.assertEqual(len(symbols), 1)
        self.assertIn(self.symbol, symbols)

    def test_rolling_ofi(self):
        for i in range(15):
            buyer_remaining = 1.0 if i < 10 else 0.0
            trade = self._create_trade(45000, 1.0, buyer_remaining=buyer_remaining, offset=i)
            self.analyzer.add_trade(trade)

        avg_ofi, recent = self.analyzer.calculate_rolling_ofi(self.symbol, window=10)
        self.assertEqual(len(recent), 10)
        self.assertIsInstance(avg_ofi, float)


if __name__ == "__main__":
    unittest.main()
