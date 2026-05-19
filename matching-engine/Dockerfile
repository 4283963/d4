FROM golang:1.21-alpine AS builder

WORKDIR /app

COPY go.mod go.sum ./
RUN go mod download

COPY . .

RUN CGO_ENABLED=0 GOOS=linux go build -o /matching-engine

FROM alpine:latest

COPY --from=builder /matching-engine /usr/local/bin/matching-engine

EXPOSE 50051

CMD ["matching-engine"]
