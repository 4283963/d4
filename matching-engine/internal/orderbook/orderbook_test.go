package orderbook

import (
	"testing"

	"matching-engine/pkg/models"
)

func TestOrderBook_AddLimitOrder(t *testing.T) {
	tradeChan := make(chan *models.Trade, 100)
	ob := NewOrderBook("BTC_USDT", tradeChan)

	buyOrder := models.NewOrder("BTC_USDT", models.Buy, models.Limit, 45000, 1.5)
	trades, err := ob.AddOrder(buyOrder)

	if err != nil {
		t.Fatalf("Unexpected error: %v", err)
	}

	if len(trades) != 0 {
		t.Errorf("Expected 0 trades, got %d", len(trades))
	}

	bestBid, vol := ob.GetBestBid()
	if bestBid != 45000 {
		t.Errorf("Expected best bid 45000, got %f", bestBid)
	}
	if vol != 1.5 {
		t.Errorf("Expected volume 1.5, got %f", vol)
	}
}

func TestOrderBook_MatchLimitOrders(t *testing.T) {
	tradeChan := make(chan *models.Trade, 100)
	ob := NewOrderBook("BTC_USDT", tradeChan)

	sellOrder := models.NewOrder("BTC_USDT", models.Sell, models.Limit, 46000, 1.0)
	trades, _ := ob.AddOrder(sellOrder)
	if len(trades) != 0 {
		t.Errorf("Expected 0 trades for first sell order, got %d", len(trades))
	}

	buyOrder := models.NewOrder("BTC_USDT", models.Buy, models.Limit, 46000, 1.0)
	trades, _ = ob.AddOrder(buyOrder)

	if len(trades) != 1 {
		t.Fatalf("Expected 1 trade, got %d", len(trades))
	}

	trade := trades[0]
	if trade.Price != 46000 {
		t.Errorf("Expected trade price 46000, got %f", trade.Price)
	}
	if trade.Quantity != 1.0 {
		t.Errorf("Expected trade quantity 1.0, got %f", trade.Quantity)
	}

	bestAsk, _ := ob.GetBestAsk()
	if bestAsk != 0 {
		t.Errorf("Expected empty ask side, got best ask %f", bestAsk)
	}
}

func TestOrderBook_PartialFill(t *testing.T) {
	tradeChan := make(chan *models.Trade, 100)
	ob := NewOrderBook("BTC_USDT", tradeChan)

	sellOrder := models.NewOrder("BTC_USDT", models.Sell, models.Limit, 46000, 2.0)
	ob.AddOrder(sellOrder)

	buyOrder := models.NewOrder("BTC_USDT", models.Buy, models.Limit, 46000, 1.0)
	trades, _ := ob.AddOrder(buyOrder)

	if len(trades) != 1 {
		t.Fatalf("Expected 1 trade, got %d", len(trades))
	}

	trade := trades[0]
	if trade.Quantity != 1.0 {
		t.Errorf("Expected trade quantity 1.0, got %f", trade.Quantity)
	}

	_, askVol := ob.GetBestAsk()
	if askVol != 1.0 {
		t.Errorf("Expected remaining ask volume 1.0, got %f", askVol)
	}
}

func TestOrderBook_MarketOrder(t *testing.T) {
	tradeChan := make(chan *models.Trade, 100)
	ob := NewOrderBook("BTC_USDT", tradeChan)

	sellOrder := models.NewOrder("BTC_USDT", models.Sell, models.Limit, 45000, 1.0)
	ob.AddOrder(sellOrder)

	sellOrder2 := models.NewOrder("BTC_USDT", models.Sell, models.Limit, 46000, 1.0)
	ob.AddOrder(sellOrder2)

	buyOrder := models.NewOrder("BTC_USDT", models.Buy, models.Market, 0, 1.5)
	trades, _ := ob.AddOrder(buyOrder)

	if len(trades) != 2 {
		t.Fatalf("Expected 2 trades, got %d", len(trades))
	}

	if trades[0].Price != 45000 || trades[0].Quantity != 1.0 {
		t.Errorf("First trade mismatch: price=%f, qty=%f", trades[0].Price, trades[0].Quantity)
	}

	if trades[1].Price != 46000 || trades[1].Quantity != 0.5 {
		t.Errorf("Second trade mismatch: price=%f, qty=%f", trades[1].Price, trades[1].Quantity)
	}
}

func TestOrderBook_CancelOrder(t *testing.T) {
	tradeChan := make(chan *models.Trade, 100)
	ob := NewOrderBook("BTC_USDT", tradeChan)

	buyOrder := models.NewOrder("BTC_USDT", models.Buy, models.Limit, 45000, 1.0)
	ob.AddOrder(buyOrder)

	success := ob.CancelOrder(buyOrder.ID)
	if !success {
		t.Error("Expected cancel to succeed")
	}

	bestBid, _ := ob.GetBestBid()
	if bestBid != 0 {
		t.Errorf("Expected best bid 0 after cancel, got %f", bestBid)
	}

	success = ob.CancelOrder("non-existent")
	if success {
		t.Error("Expected cancel to fail for non-existent order")
	}
}

func TestOrderBook_MultiplePriceLevels(t *testing.T) {
	tradeChan := make(chan *models.Trade, 100)
	ob := NewOrderBook("BTC_USDT", tradeChan)

	ob.AddOrder(models.NewOrder("BTC_USDT", models.Sell, models.Limit, 47000, 1.0))
	ob.AddOrder(models.NewOrder("BTC_USDT", models.Sell, models.Limit, 46000, 1.0))
	ob.AddOrder(models.NewOrder("BTC_USDT", models.Sell, models.Limit, 45000, 1.0))

	bestAsk, _ := ob.GetBestAsk()
	if bestAsk != 45000 {
		t.Errorf("Expected best ask 45000, got %f", bestAsk)
	}

	buyOrder := models.NewOrder("BTC_USDT", models.Buy, models.Limit, 47000, 2.5)
	trades, _ := ob.AddOrder(buyOrder)

	if len(trades) != 3 {
		t.Fatalf("Expected 3 trades, got %d", len(trades))
	}

	remainingAsk, _ := ob.GetBestAsk()
	if remainingAsk != 47000 {
		t.Errorf("Expected remaining best ask 47000, got %f", remainingAsk)
	}
}
