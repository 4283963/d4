//go:build ignore

package main

import (
	"context"
	"flag"
	"fmt"
	"log"
	"math/rand"
	"sync"
	"sync/atomic"
	"time"

	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials/insecure"
	pb "matching-engine/proto"
)

func main() {
	addr := flag.String("addr", "localhost:50051", "gRPC server address")
	orders := flag.Int("orders", 10000, "Number of orders to submit")
	concurrency := flag.Int("concurrency", 100, "Number of concurrent workers")
	symbol := flag.String("symbol", "BTC_USDT", "Trading symbol")
	flag.Parse()

	conn, err := grpc.Dial(*addr, grpc.WithTransportCredentials(insecure.NewCredentials()))
	if err != nil {
		log.Fatalf("Failed to connect: %v", err)
	}
	defer conn.Close()

	client := pb.NewMatchingEngineClient(conn)

	var successCount int64
	var failCount int64
	var totalLatency int64

	startTime := time.Now()

	var wg sync.WaitGroup
	orderCh := make(chan int, *orders)

	for i := 0; i < *concurrency; i++ {
		wg.Add(1)
		go func(workerID int) {
			defer wg.Done()
			for range orderCh {
				side := pb.OrderSide_BUY
				if rand.Intn(2) == 1 {
					side = pb.OrderSide_SELL
				}

				orderType := pb.OrderType_LIMIT
				if rand.Intn(10) == 0 {
					orderType = pb.OrderType_MARKET
				}

				price := 45000.0 + rand.Float64()*1000
				quantity := 0.1 + rand.Float64()*2.0

				req := &pb.OrderRequest{
					Symbol:   *symbol,
					Side:     side,
					Type:     orderType,
					Price:    price,
					Quantity: quantity,
					ClientId: fmt.Sprintf("worker_%d", workerID),
				}

				orderStart := time.Now()
				_, err := client.SubmitOrder(context.Background(), req)
				latency := time.Since(orderStart).Microseconds()

				atomic.AddInt64(&totalLatency, latency)
				if err != nil {
					atomic.AddInt64(&failCount, 1)
				} else {
					atomic.AddInt64(&successCount, 1)
				}
			}
		}(i)
	}

	for i := 0; i < *orders; i++ {
		orderCh <- i
	}
	close(orderCh)

	wg.Wait()

	elapsed := time.Since(startTime)
	throughput := float64(*orders) / elapsed.Seconds()
	avgLatency := float64(totalLatency) / float64(*orders)

	fmt.Printf("\nLoad Test Results:\n")
	fmt.Printf("==================\n")
	fmt.Printf("Total orders:      %d\n", *orders)
	fmt.Printf("Successful:        %d\n", successCount)
	fmt.Printf("Failed:            %d\n", failCount)
	fmt.Printf("Elapsed time:      %v\n", elapsed)
	fmt.Printf("Throughput:        %.2f orders/sec\n", throughput)
	fmt.Printf("Avg latency:       %.2f microseconds\n", avgLatency)
	fmt.Printf("Concurrency:       %d workers\n", *concurrency)
}
