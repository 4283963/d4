package models

import (
	"sync"
	"time"

	"github.com/google/uuid"
)

type Side int

const (
	Buy Side = iota
	Sell
)

type OrderType int

const (
	Limit OrderType = iota
	Market
	Iceberg
)

type OrderStatus int

const (
	Pending OrderStatus = iota
	PartialFilled
	FullyFilled
	Cancelled
)

type Order struct {
	ID                    string
	Symbol                string
	Side                  Side
	Type                  OrderType
	Price                 float64
	Quantity              float64
	FilledQuantity        float64
	Status                OrderStatus
	CreatedAt             int64
	Prev                  *Order
	Next                  *Order
	PriceLevel            *PriceLevel
	IcebergVisibleQty     float64
	IcebergTotalQty       float64
	IcebergCurrentVisible float64
	IcebergParentID       string
	IsIcebergChild        bool
	RefreshCount          int32
}

type Trade struct {
	ID                  string
	Symbol              string
	Price               float64
	Quantity            float64
	BuyerOrderID        string
	SellerOrderID       string
	Timestamp           int64
	BuyerRemaining      float64
	SellerRemaining     float64
	SlippageBps         float64
	IsIcebergTrade      bool
	IcebergParentOrderID string
	MidPrice            float64
}

type PriceLevel struct {
	Price       float64
	Head        *Order
	Tail        *Order
	Volume      float64
	OrderCount  int32
	Mu          sync.Mutex
}

func NewOrder(symbol string, side Side, orderType OrderType, price, quantity float64) *Order {
	return &Order{
		ID:        uuid.New().String(),
		Symbol:    symbol,
		Side:      side,
		Type:      orderType,
		Price:     price,
		Quantity:  quantity,
		Status:    Pending,
		CreatedAt: time.Now().UnixNano(),
	}
}

func NewIcebergOrder(symbol string, side Side, price, totalQty, visibleQty float64) *Order {
	parentID := uuid.New().String()
	return &Order{
		ID:                    parentID,
		Symbol:                symbol,
		Side:                  side,
		Type:                  Iceberg,
		Price:                 price,
		Quantity:              visibleQty,
		IcebergVisibleQty:     visibleQty,
		IcebergTotalQty:       totalQty,
		IcebergCurrentVisible: visibleQty,
		IcebergParentID:       parentID,
		Status:                Pending,
		CreatedAt:             time.Now().UnixNano(),
	}
}

func (o *Order) RemainingQuantity() float64 {
	return o.Quantity - o.FilledQuantity
}

func (o *Order) IsFilled() bool {
	return o.FilledQuantity >= o.Quantity
}

func (o *Order) IsIceberg() bool {
	return o.Type == Iceberg
}

func (o *Order) IcebergTotalRemaining() float64 {
	if !o.IsIceberg() {
		return o.RemainingQuantity()
	}
	return o.IcebergTotalQty - o.FilledQuantity
}

func (o *Order) NeedsIcebergRefresh() bool {
	if !o.IsIceberg() {
		return false
	}
	visibleRemaining := o.IcebergCurrentVisible - o.FilledQuantity
	return visibleRemaining <= 0 && o.IcebergTotalRemaining() > 0
}

