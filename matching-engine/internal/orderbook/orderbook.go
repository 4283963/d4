package orderbook

import (
	"fmt"
	"sync"
	"sync/atomic"
	"time"

	"github.com/emirpasic/gods/trees/redblacktree"
	"github.com/google/uuid"
	"matching-engine/pkg/models"
)

type OrderBook struct {
	symbol         string
	bids           *redblacktree.Tree
	asks           *redblacktree.Tree
	orders         sync.Map
	bidLevels      sync.Map
	askLevels      sync.Map
	mu             sync.RWMutex
	tradeChan      chan *models.Trade
	icebergManager *IcebergManager
	midPrice       float64
	lastPrice      float64
}

func NewOrderBook(symbol string, tradeChan chan *models.Trade) *OrderBook {
	ob := &OrderBook{
		symbol:         symbol,
		bids:           redblacktree.NewWithFloat64Comparator(),
		asks:           redblacktree.NewWithFloat64Comparator(),
		tradeChan:      tradeChan,
		icebergManager: NewIcebergManager(),
	}
	return ob
}

func (ob *OrderBook) AddOrder(order *models.Order) ([]*models.Trade, error) {
	if order.Quantity <= 0 {
		return nil, fmt.Errorf("invalid quantity")
	}

	if order.IsIceberg() {
		return ob.addIcebergOrder(order)
	}

	ob.orders.Store(order.ID, order)

	var trades []*models.Trade

	if order.Type == models.Market {
		trades = ob.matchMarketOrder(order)
	} else {
		trades = ob.matchLimitOrder(order)
		if !order.IsFilled() && order.RemainingQuantity() > 0 {
			ob.addToOrderBook(order)
		}
	}

	if order.IsFilled() {
		order.Status = models.FullyFilled
	} else if order.FilledQuantity > 0 {
		order.Status = models.PartialFilled
	}

	ob.calculateSlippage(trades)
	ob.sendTradesAsync(trades)

	return trades, nil
}

func (ob *OrderBook) addIcebergOrder(parent *models.Order) ([]*models.Trade, error) {
	if parent.IcebergVisibleQty <= 0 || parent.IcebergTotalQty < parent.IcebergVisibleQty {
		return nil, fmt.Errorf("invalid iceberg parameters")
	}

	ob.icebergManager.RegisterParent(parent)
	ob.orders.Store(parent.ID, parent)

	visibleQty := parent.IcebergVisibleQty
	remaining := parent.IcebergTotalQty
	if remaining < visibleQty {
		visibleQty = remaining
	}

	child := &models.Order{
		ID:                    uuid.New().String(),
		Symbol:                parent.Symbol,
		Side:                  parent.Side,
		Type:                  models.Limit,
		Price:                 parent.Price,
		Quantity:              visibleQty,
		IcebergParentID:       parent.ID,
		IsIcebergChild:        true,
		Status:                models.Pending,
		CreatedAt:             parent.CreatedAt,
	}

	ob.orders.Store(child.ID, child)

	var trades []*models.Trade
	trades = ob.matchLimitOrder(child)

	parent.FilledQuantity += child.FilledQuantity
	ob.icebergManager.OnChildFilled(child.ID, child.FilledQuantity)

	if !child.IsFilled() && child.RemainingQuantity() > 0 {
		ob.addToOrderBook(child)
	} else if child.IsFilled() && parent.IcebergTotalRemaining() > 0 {
		ob.icebergManager.RefreshIceberg(parent, ob)
	}

	if child.IsFilled() {
		child.Status = models.FullyFilled
	} else if child.FilledQuantity > 0 {
		child.Status = models.PartialFilled
	}

	if parent.IcebergTotalRemaining() <= 0 {
		parent.Status = models.FullyFilled
	}

	ob.markIcebergTrades(trades, parent.ID)
	ob.calculateSlippage(trades)
	ob.sendTradesAsync(trades)

	return trades, nil
}

func (ob *OrderBook) markIcebergTrades(trades []*models.Trade, parentID string) {
	for _, trade := range trades {
		trade.IsIcebergTrade = true
		trade.IcebergParentOrderID = parentID
	}
}

func (ob *OrderBook) calculateSlippage(trades []*models.Trade) {
	if len(trades) == 0 {
		return
	}

	bestBid, hasBid := ob.GetBestBid()
	bestAsk, hasAsk := ob.GetBestAsk()

	var midPrice float64
	if hasBid && hasAsk {
		midPrice = (bestBid + bestAsk) / 2.0
		ob.midPrice = midPrice
	}

	for _, trade := range trades {
		trade.MidPrice = midPrice
		if midPrice > 0 {
			slippage := (trade.Price - midPrice) / midPrice * 10000.0
			trade.SlippageBps = slippage
		}
		ob.lastPrice = trade.Price
	}
}

func (ob *OrderBook) GetBestBid() (float64, bool) {
	ob.mu.RLock()
	defer ob.mu.RUnlock()
	bestBidPrice, ok := ob.bids.Right()
	if !ok {
		return 0, false
	}
	return bestBidPrice.Key.(float64), true
}

func (ob *OrderBook) GetBestAsk() (float64, bool) {
	ob.mu.RLock()
	defer ob.mu.RUnlock()
	bestAskPrice, ok := ob.asks.Left()
	if !ok {
		return 0, false
	}
	return bestAskPrice.Key.(float64), true
}

func (ob *OrderBook) sendTradesAsync(trades []*models.Trade) {
	if ob.tradeChan == nil || len(trades) == 0 {
		return
	}
	go func() {
		for _, trade := range trades {
			select {
			case ob.tradeChan <- trade:
			default:
			}
		}
	}()
}

func (ob *OrderBook) matchLimitOrder(order *models.Order) []*models.Trade {
	var trades []*models.Trade

	if order.Side == models.Buy {
		for !order.IsFilled() {
			ob.mu.RLock()
			bestAskPrice, ok := ob.asks.Left()
			ob.mu.RUnlock()
			if !ok {
				break
			}
			askPrice := bestAskPrice.Key.(float64)
			if askPrice > order.Price {
				break
			}

			levelVal, _ := ob.askLevels.Load(askPrice)
			level, ok := levelVal.(*models.PriceLevel)
			if !ok || level == nil {
				ob.mu.Lock()
				ob.asks.Remove(askPrice)
				ob.askLevels.Delete(askPrice)
				ob.mu.Unlock()
				continue
			}

			levelTrades := ob.matchPriceLevel(order, level, models.Sell)
			trades = append(trades, levelTrades...)

			if atomic.LoadInt32(&level.OrderCount) == 0 {
				ob.mu.Lock()
				if atomic.LoadInt32(&level.OrderCount) == 0 {
					ob.asks.Remove(askPrice)
					ob.askLevels.Delete(askPrice)
				}
				ob.mu.Unlock()
			}
		}
	} else {
		for !order.IsFilled() {
			ob.mu.RLock()
			bestBidPrice, ok := ob.bids.Right()
			ob.mu.RUnlock()
			if !ok {
				break
			}
			bidPrice := bestBidPrice.Key.(float64)
			if bidPrice < order.Price {
				break
			}

			levelVal, _ := ob.bidLevels.Load(bidPrice)
			level, ok := levelVal.(*models.PriceLevel)
			if !ok || level == nil {
				ob.mu.Lock()
				ob.bids.Remove(bidPrice)
				ob.bidLevels.Delete(bidPrice)
				ob.mu.Unlock()
				continue
			}

			levelTrades := ob.matchPriceLevel(order, level, models.Buy)
			trades = append(trades, levelTrades...)

			if atomic.LoadInt32(&level.OrderCount) == 0 {
				ob.mu.Lock()
				if atomic.LoadInt32(&level.OrderCount) == 0 {
					ob.bids.Remove(bidPrice)
					ob.bidLevels.Delete(bidPrice)
				}
				ob.mu.Unlock()
			}
		}
	}

	return trades
}

func (ob *OrderBook) matchMarketOrder(order *models.Order) []*models.Trade {
	var trades []*models.Trade

	if order.Side == models.Buy {
		for !order.IsFilled() {
			ob.mu.RLock()
			bestAskPrice, ok := ob.asks.Left()
			ob.mu.RUnlock()
			if !ok {
				break
			}
			askPrice := bestAskPrice.Key.(float64)

			levelVal, _ := ob.askLevels.Load(askPrice)
			level, ok := levelVal.(*models.PriceLevel)
			if !ok || level == nil {
				ob.mu.Lock()
				ob.asks.Remove(askPrice)
				ob.askLevels.Delete(askPrice)
				ob.mu.Unlock()
				continue
			}

			levelTrades := ob.matchPriceLevel(order, level, models.Sell)
			trades = append(trades, levelTrades...)

			if atomic.LoadInt32(&level.OrderCount) == 0 {
				ob.mu.Lock()
				if atomic.LoadInt32(&level.OrderCount) == 0 {
					ob.asks.Remove(askPrice)
					ob.askLevels.Delete(askPrice)
				}
				ob.mu.Unlock()
			}
		}
	} else {
		for !order.IsFilled() {
			ob.mu.RLock()
			bestBidPrice, ok := ob.bids.Right()
			ob.mu.RUnlock()
			if !ok {
				break
			}
			bidPrice := bestBidPrice.Key.(float64)

			levelVal, _ := ob.bidLevels.Load(bidPrice)
			level, ok := levelVal.(*models.PriceLevel)
			if !ok || level == nil {
				ob.mu.Lock()
				ob.bids.Remove(bidPrice)
				ob.bidLevels.Delete(bidPrice)
				ob.mu.Unlock()
				continue
			}

			levelTrades := ob.matchPriceLevel(order, level, models.Buy)
			trades = append(trades, levelTrades...)

			if atomic.LoadInt32(&level.OrderCount) == 0 {
				ob.mu.Lock()
				if atomic.LoadInt32(&level.OrderCount) == 0 {
					ob.bids.Remove(bidPrice)
					ob.bidLevels.Delete(bidPrice)
				}
				ob.mu.Unlock()
			}
		}
	}

	return trades
}

func (ob *OrderBook) matchPriceLevel(taker *models.Order, level *models.PriceLevel, makerSide models.Side) []*models.Trade {
	if level == nil {
		return nil
	}

	level.Mu.Lock()
	defer level.Mu.Unlock()

	var trades []*models.Trade
	current := level.Head

	for current != nil && !taker.IsFilled() {
		tradeQty := min(taker.RemainingQuantity(), current.RemainingQuantity())
		if tradeQty <= 0 {
			current = current.Next
			continue
		}

		trade := &models.Trade{
			ID:              uuid.New().String(),
			Symbol:          ob.symbol,
			Price:           level.Price,
			Quantity:        tradeQty,
			Timestamp:       time.Now().UnixNano(),
		}

		if makerSide == models.Buy {
			trade.BuyerOrderID = current.ID
			trade.SellerOrderID = taker.ID
		} else {
			trade.BuyerOrderID = taker.ID
			trade.SellerOrderID = current.ID
		}

		taker.FilledQuantity += tradeQty
		current.FilledQuantity += tradeQty
		atomic.AddFloat64(&level.Volume, -tradeQty)
		trade.BuyerRemaining = taker.RemainingQuantity()
		trade.SellerRemaining = current.RemainingQuantity()

		var next *models.Order
		if current.IsFilled() {
			current.Status = models.FullyFilled
			next = current.Next
			ob.removeOrderFromLevelLocked(current, level)
			ob.orders.Delete(current.ID)
		} else {
			next = current.Next
		}

		trades = append(trades, trade)
		current = next
	}

	return trades
}

func (ob *OrderBook) addToOrderBook(order *models.Order) {
	var tree *redblacktree.Tree
	var levels *sync.Map

	if order.Side == models.Buy {
		tree = ob.bids
		levels = &ob.bidLevels
	} else {
		tree = ob.asks
		levels = &ob.askLevels
	}

	var level *models.PriceLevel
	levelVal, exists := levels.Load(order.Price)

	if !exists {
		ob.mu.Lock()
		levelVal, exists = levels.Load(order.Price)
		if !exists {
			level = &models.PriceLevel{
				Price: order.Price,
			}
			levels.Store(order.Price, level)
			tree.Put(order.Price, level)
		} else {
			level = levelVal.(*models.PriceLevel)
		}
		ob.mu.Unlock()
	} else {
		level = levelVal.(*models.PriceLevel)
	}

	if level == nil {
		return
	}

	level.Mu.Lock()
	defer level.Mu.Unlock()

	order.PriceLevel = level
	if level.Head == nil {
		level.Head = order
		level.Tail = order
	} else {
		level.Tail.Next = order
		order.Prev = level.Tail
		level.Tail = order
	}

	atomic.AddFloat64(&level.Volume, order.RemainingQuantity())
	atomic.AddInt32(&level.OrderCount, 1)
}

func (ob *OrderBook) removeOrderFromLevelLocked(order *models.Order, level *models.PriceLevel) {
	if level == nil || order == nil {
		return
	}

	if order.Prev != nil {
		order.Prev.Next = order.Next
	} else {
		level.Head = order.Next
	}

	if order.Next != nil {
		order.Next.Prev = order.Prev
	} else {
		level.Tail = order.Prev
	}

	atomic.AddInt32(&level.OrderCount, -1)
	order.Prev = nil
	order.Next = nil
	order.PriceLevel = nil
}

func (ob *OrderBook) CancelOrder(orderID string) bool {
	orderVal, exists := ob.orders.Load(orderID)
	if !exists {
		return false
	}

	order := orderVal.(*models.Order)
	if order == nil {
		return false
	}

	if order.Status == models.FullyFilled || order.Status == models.Cancelled {
		return false
	}

	level := order.PriceLevel
	if level != nil {
		level.Mu.Lock()

		atomic.AddFloat64(&level.Volume, -order.RemainingQuantity())
		ob.removeOrderFromLevelLocked(order, level)

		levelCount := atomic.LoadInt32(&level.OrderCount)
		level.Mu.Unlock()

		if levelCount == 0 {
			ob.mu.Lock()
			if atomic.LoadInt32(&level.OrderCount) == 0 {
				if order.Side == models.Buy {
					ob.bids.Remove(level.Price)
					ob.bidLevels.Delete(level.Price)
				} else {
					ob.asks.Remove(level.Price)
					ob.askLevels.Delete(level.Price)
				}
			}
			ob.mu.Unlock()
		}
	}

	order.Status = models.Cancelled
	ob.orders.Delete(orderID)
	return true
}

func (ob *OrderBook) GetBestBid() (float64, float64) {
	ob.mu.RLock()
	best, ok := ob.bids.Right()
	ob.mu.RUnlock()

	if !ok {
		return 0, 0
	}

	level := best.Value.(*models.PriceLevel)
	if level == nil {
		return 0, 0
	}

	return level.Price, atomic.LoadFloat64(&level.Volume)
}

func (ob *OrderBook) GetBestAsk() (float64, float64) {
	ob.mu.RLock()
	best, ok := ob.asks.Left()
	ob.mu.RUnlock()

	if !ok {
		return 0, 0
	}

	level := best.Value.(*models.PriceLevel)
	if level == nil {
		return 0, 0
	}

	return level.Price, atomic.LoadFloat64(&level.Volume)
}

func min(a, b float64) float64 {
	if a < b {
		return a
	}
	return b
}
