package llm

import (
	"context"
	"encoding/json"
)

type ChatMessage struct {
	Role    string `json:"role"`
	Content string `json:"content"`
}

type MLContract struct {
	SessionID   string          `json:"session_id"`
	UserMessage string          `json:"user_message"`
	ChatHistory []ChatMessage   `json:"chat_history"`
	TestResults json.RawMessage `json:"test_results"`
}

type Service interface {
	GenerateStream(ctx context.Context, req MLContract, chunkChan chan<- string) error
}
