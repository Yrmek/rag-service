package llm

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"net"
	"net/http"
	"strings"
	"time"
)

type MLApiService struct {
	baseURL string
	client  *http.Client
}

func NewMLApiService(baseURL string, timeout time.Duration) *MLApiService {
	transport := &http.Transport{
		DialContext: (&net.Dialer{
			Timeout:   timeout,
			KeepAlive: 30 * time.Second,
		}).DialContext,
		ResponseHeaderTimeout: timeout,
	}
	return &MLApiService{
		baseURL: baseURL,
		client:  &http.Client{Transport: transport},
	}
}

func (s *MLApiService) GenerateStream(ctx context.Context, req MLContract, chunkChan chan<- string) error {
	defer close(chunkChan)

	reqBody := map[string]any{
		"session_id":    req.SessionID,
		"current_query": req.UserMessage,
		"chat_history":  req.ChatHistory,
	}

	if len(req.TestResults) > 0 {
		reqBody["test_results"] = req.TestResults
	}

	jsonData, err := json.Marshal(reqBody)
	if err != nil {
		return fmt.Errorf("failed to marshal ML request: %w", err)
	}

	url := fmt.Sprintf("%s/api/v1/chat/stream", s.baseURL)
	httpReq, err := http.NewRequestWithContext(ctx, http.MethodPost, url, bytes.NewBuffer(jsonData))
	if err != nil {
		return err
	}
	httpReq.Header.Set("Content-Type", "application/json")

	resp, err := s.client.Do(httpReq)
	if err != nil {
		return fmt.Errorf("ML API request failed: %w", err)
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("ML API error: status %d", resp.StatusCode)
	}

	scanner := bufio.NewScanner(resp.Body)
	scanner.Buffer(make([]byte, 256*1024), 256*1024)

	var currentEvent string

	for scanner.Scan() {
		if ctx.Err() != nil {
			return ctx.Err()
		}

		line := scanner.Text()

		if strings.HasPrefix(line, "event: ") {
			currentEvent = strings.TrimPrefix(line, "event: ")
			continue
		}

		if strings.HasPrefix(line, "data: ") {
			dataStr := strings.TrimPrefix(line, "data: ")

			switch currentEvent {
			case "metadata":
				select {
				case chunkChan <- "[META]" + dataStr:
				case <-ctx.Done():
					return ctx.Err()
				}
			case "action":
				select {
				case chunkChan <- "[ACTION]" + dataStr:
				case <-ctx.Done():
					return ctx.Err()
				}
			case "sources":
				select {
				case chunkChan <- "[SOURCES]" + dataStr:
				case <-ctx.Done():
					return ctx.Err()
				}
			case "message":
				var chunkContent string
				if err := json.Unmarshal([]byte(dataStr), &chunkContent); err == nil {
					select {
					case chunkChan <- chunkContent:
					case <-ctx.Done():
						return ctx.Err()
					}
				}
			}
		}
	}
	return scanner.Err()
}
