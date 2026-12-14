FROM golang:1.24.5-alpine AS builder

WORKDIR /app

COPY go.mod go.sum ./
RUN go mod download


COPY . .

RUN CGO_ENABLED=0 GOOS=linux go build -o /app/server ./cmd/server/main.go

FROM alpine:latest

RUN apk --no-cache add ca-certificates

WORKDIR /app

COPY --from=builder /app/server .

COPY --from=builder /app/static ./static

ENV HTTP_PORT=8082
ENV STATIC_DIR=./static

EXPOSE 8082

CMD ["./server"]