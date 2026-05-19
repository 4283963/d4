package engine

import (
	"sync"

	"matching-engine/internal/orderbook"
	"matching-engine/pkg/models"
)

type MatchingEngine struct {
	orderBooks map[string]*orderbook.OrderBook
	mu         sync.RWMutex
	tradeChan  chan *models.Trade
}

func NewMatchingEngine(tradeChanSize int) *MatchingEngine {
	return &MatchingEngine{
		orderBooks: make(map[string]*orderbook.OrderBook),
		tradeChan:  make(chan *models.Trade, tradeChanSize),
	}
}

func (e *MatchingEngine) GetOrCreateOrderBook(symbol string) *orderbook.OrderBook {
	e.mu.RLock()
	ob, exists := e.orderBooks[symbol]
	e.mu.RUnlock()

	if exists {
		return ob
	}

	e.mu.Lock()
	defer e.mu.Unlock()

	ob, exists = e.orderBooks[symbol]
	if !exists {
		ob = orderbook.NewOrderBook(symbol, e.tradeChan)
		e.orderBooks[symbol] = ob
	}

	return ob
}

func (e *MatchingEngine) SubmitOrder(order *models.Order) ([]*models.Trade, error) {
	ob := e.GetOrCreateOrderBook(order.Symbol)
	return ob.AddOrder(order)
}

func (e *MatchingEngine) CancelOrder(symbol, orderID string) bool {
	ob := e.GetOrCreateOrderBook(symbol)
	return ob.CancelOrder(orderID)
}

func (e *MatchingEngine) GetMarketData(symbol string) (bestBid, bestAsk, bidVol, askVol float64) {
	ob := e.GetOrCreateOrderBook(symbol)
	bestBid, bidVol = ob.GetBestBid()
	bestAsk, askVol = ob.GetBestAsk()
	return
}

func (e *MatchingEngine) TradeChannel() <-chan *models.Trade {
	return e.tradeChan
}
