package orderbook

import (
	"sync"
	"sync/atomic"

	"matching-engine/pkg/models"
)

type IcebergManager struct {
	parentOrders sync.Map
	childToParent sync.Map
	mu           sync.RWMutex
}

func NewIcebergManager() *IcebergManager {
	return &IcebergManager{}
}

func (im *IcebergManager) RegisterParent(parent *models.Order) {
	if !parent.IsIceberg() {
		return
	}
	im.parentOrders.Store(parent.ID, parent)
}

func (im *IcebergManager) GetParent(parentID string) *models.Order {
	val, exists := im.parentOrders.Load(parentID)
	if !exists {
		return nil
	}
	return val.(*models.Order)
}

func (im *IcebergManager) RefreshIceberg(parent *models.Order, ob *OrderBook) (*models.Order, bool) {
	if !parent.IsIceberg() {
		return nil, false
	}

	remaining := parent.IcebergTotalRemaining()
	if remaining <= 0 {
		return nil, false
	}

	visibleQty := parent.IcebergVisibleQty
	if remaining < visibleQty {
		visibleQty = remaining
	}

	child := &models.Order{
		ID:                    models.NewOrder(parent.Symbol, parent.Side, models.Limit, parent.Price, visibleQty).ID,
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

	atomic.AddInt32(&parent.RefreshCount, 1)
	parent.IcebergCurrentVisible = visibleQty
	im.childToParent.Store(child.ID, parent.ID)

	trades, err := ob.AddOrder(child)
	if err != nil {
		return nil, false
	}

	parent.FilledQuantity += child.FilledQuantity

	return child, len(trades) > 0
}

func (im *IcebergManager) OnChildFilled(childID string, filledQty float64) {
	parentID, exists := im.childToParent.Load(childID)
	if !exists {
		return
	}

	parent := im.GetParent(parentID.(string))
	if parent == nil {
		return
	}

	atomic.AddFloat64(&parent.FilledQuantity, filledQty)
}

func (im *IcebergManager) CancelIceberg(parentID string, ob *OrderBook) bool {
	parent := im.GetParent(parentID)
	if parent == nil {
		return false
	}

	parent.Status = models.Cancelled
	im.parentOrders.Delete(parentID)
	return true
}

func (im *IcebergManager) GetIcebergStatus(parentID string) *models.Order {
	return im.GetParent(parentID)
}

func (im *IcebergManager) GetAllIcebergOrders(symbol string) []*models.Order {
	var orders []*models.Order
	im.parentOrders.Range(func(key, value interface{}) bool {
		order := value.(*models.Order)
		if order.Symbol == symbol {
			orders = append(orders, order)
		}
		return true
	})
	return orders
}
