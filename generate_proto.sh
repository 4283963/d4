#!/bin/bash
set -e

echo "Generating Go protobuf files..."
cd matching-engine
protoc --go_out=. --go_opt=paths=source_relative \
    --go-grpc_out=. --go-grpc_opt=paths=source_relative \
    ../proto/matching.proto
cd ..

echo "Generating Python protobuf files..."
mkdir -p risk-analyzer/proto
python -m grpc_tools.protoc -I./proto \
    --python_out=risk-analyzer/proto \
    --grpc_python_out=risk-analyzer/proto \
    proto/matching.proto

touch risk-analyzer/proto/__init__.py

echo "Proto generation complete!"
