package grpc

import (
	"context"
	"net"
	"sync"
	"time"

	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"
	pb "matching-engine/proto"
	"matching-engine/internal/engine"
	"matching-engine/pkg/models"
)

type MatchingServer struct {
	pb.UnimplementedMatchingEngineServer
	engine         *engine.MatchingEngine
	streamClients  map[string]map[pb.MatchingEngine_StreamTradesServer]bool
	streamMu       sync.RWMutex
}

func NewMatchingServer(eng *engine.MatchingEngine) *MatchingServer {
	return &MatchingServer{
		engine:        eng,
		streamClients: make(map[string]map[pb.MatchingEngine_StreamTradesServer]bool),
	}
}

func (s *MatchingServer) SubmitOrder(ctx context.Context, req *pb.OrderRequest) (*pb.OrderResponse, error) {
	var side models.Side
	if req.Side == pb.OrderSide_BUY {
		side = models.Buy
	} else {
		side = models.Sell
	}

	var orderType models.OrderType
	if req.Type == pb.OrderType_MARKET {
		orderType = models.Market
	} else {
		orderType = models.Limit
	}

	order := models.NewOrder(req.Symbol, side, orderType, req.Price, req.Quantity)

	trades, err := s.engine.SubmitOrder(order)
	if err != nil {
		return nil, status.Errorf(codes.InvalidArgument, "failed to submit order: %v", err)
	}

	pbTrades := make([]*pb.Trade, len(trades))
	var totalValue float64
	for i, t := range trades {
		pbTrades[i] = &pb.Trade{
			TradeId:         t.ID,
			Symbol:          t.Symbol,
			Price:           t.Price,
			Quantity:        t.Quantity,
			BuyerOrderId:    t.BuyerOrderID,
			SellerOrderId:   t.SellerOrderID,
			Timestamp:       t.Timestamp,
			BuyerRemaining:  t.BuyerRemaining,
			SellerRemaining: t.SellerRemaining,
		}
		totalValue += t.Price * t.Quantity
	}

	var avgPrice float64
	if order.FilledQuantity > 0 {
		avgPrice = totalValue / order.FilledQuantity
	}

	return &pb.OrderResponse{
		OrderId:         order.ID,
		Status:          convertStatus(order.Status),
		FilledQuantity:  order.FilledQuantity,
		AveragePrice:    avgPrice,
		Trades:          pbTrades,
	}, nil
}

func (s *MatchingServer) CancelOrder(ctx context.Context, req *pb.CancelRequest) (*pb.CancelResponse, error) {
	success := s.engine.CancelOrder(req.Symbol, req.OrderId)
	return &pb.CancelResponse{
		Success: success,
		OrderId: req.OrderId,
	}, nil
}

func (s *MatchingServer) GetMarketData(ctx context.Context, req *pb.MarketDataRequest) (*pb.MarketData, error) {
	bestBid, bestAsk, bidVol, askVol := s.engine.GetMarketData(req.Symbol)
	return &pb.MarketData{
		Symbol:    req.Symbol,
		BestBid:   bestBid,
		BestAsk:   bestAsk,
		BidVolume: bidVol,
		AskVolume: askVol,
		Timestamp: time.Now().UnixNano(),
	}, nil
}

func (s *MatchingServer) StreamTrades(req *pb.MarketDataRequest, stream pb.MatchingEngine_StreamTradesServer) error {
	s.streamMu.Lock()
	if _, exists := s.streamClients[req.Symbol]; !exists {
		s.streamClients[req.Symbol] = make(map[pb.MatchingEngine_StreamTradesServer]bool)
	}
	s.streamClients[req.Symbol][stream] = true
	s.streamMu.Unlock()

	defer func() {
		s.streamMu.Lock()
		delete(s.streamClients[req.Symbol], stream)
		if len(s.streamClients[req.Symbol]) == 0 {
			delete(s.streamClients, req.Symbol)
		}
		s.streamMu.Unlock()
	}()

	<-stream.Context().Done()
	return nil
}

func (s *MatchingServer) BroadcastTrade(trade *models.Trade) {
	pbTrade := &pb.Trade{
		TradeId:         trade.ID,
		Symbol:          trade.Symbol,
		Price:           trade.Price,
		Quantity:        trade.Quantity,
		BuyerOrderId:    trade.BuyerOrderID,
		SellerOrderId:   trade.SellerOrderID,
		Timestamp:       trade.Timestamp,
		BuyerRemaining:  trade.BuyerRemaining,
		SellerRemaining: trade.SellerRemaining,
	}

	s.streamMu.RLock()
	clients, exists := s.streamClients[trade.Symbol]
	s.streamMu.RUnlock()

	if !exists {
		return
	}

	s.streamMu.RLock()
	for client := range clients {
		if err := client.Send(pbTrade); err != nil {
		}
	}
	s.streamMu.RUnlock()
}

func convertStatus(status models.OrderStatus) pb.OrderStatus {
	switch status {
	case models.Pending:
		return pb.OrderStatus_PENDING
	case models.PartialFilled:
		return pb.OrderStatus_PARTIAL_FILLED
	case models.FullyFilled:
		return pb.OrderStatus_FULLY_FILLED
	case models.Cancelled:
		return pb.OrderStatus_CANCELLED
	default:
		return pb.OrderStatus_PENDING
	}
}

func StartGRPCServer(addr string, engine *engine.MatchingEngine) (*grpc.Server, error) {
	lis, err := net.Listen("tcp", addr)
	if err != nil {
		return nil, err
	}

	server := grpc.NewServer(
		grpc.MaxRecvMsgSize(1024*1024*10),
		grpc.MaxSendMsgSize(1024*1024*10),
	)

	matchingServer := NewMatchingServer(engine)
	pb.RegisterMatchingEngineServer(server, matchingServer)

	go func() {
		for trade := range engine.TradeChannel() {
			matchingServer.BroadcastTrade(trade)
		}
	}()

	go func() {
		if err := server.Serve(lis); err != nil {
		}
	}()

	return server, nil
}
