package main

import (
	"flag"
	"fmt"
	"log"
	"os"
	"os/signal"
	"syscall"

	grpcserver "matching-engine/internal/grpc"
	"matching-engine/internal/engine"
)

func main() {
	port := flag.String("port", "50051", "gRPC server port")
	tradeChanSize := flag.Int("trade-chan-size", 10000, "Trade channel buffer size")
	flag.Parse()

	addr := fmt.Sprintf(":%s", *port)

	eng := engine.NewMatchingEngine(*tradeChanSize)

	log.Printf("Starting matching engine on %s...", addr)

	server, err := grpcserver.StartGRPCServer(addr, eng)
	if err != nil {
		log.Fatalf("Failed to start gRPC server: %v", err)
	}

	log.Println("Matching engine started successfully")

	sigCh := make(chan os.Signal, 1)
	signal.Notify(sigCh, syscall.SIGINT, syscall.SIGTERM)
	<-sigCh

	log.Println("Shutting down matching engine...")
	server.GracefulStop()
	log.Println("Matching engine stopped")
}
