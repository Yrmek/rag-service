package handlers

import (
	"context"
	"encoding/json"
	"fmt"
	"log"
	"net/http"
	"strconv"
	"strings"
	"unicode/utf8"

	"github.com/Yrmek/rag-service/backend/internal/llm"
	"github.com/Yrmek/rag-service/backend/internal/storage"
	"github.com/google/uuid"
)

type ChatHandler struct {
	llmService   llm.Service
	repo         storage.ChatRepository
	historyLimit int
}

func NewChatHandler(llmService llm.Service, repo storage.ChatRepository, historyLimit int) *ChatHandler {
	return &ChatHandler{
		llmService:   llmService,
		repo:         repo,
		historyLimit: historyLimit,
	}
}

type askRequest struct {
	Query string `json:"query"`
}

func (h *ChatHandler) HandleAsk(w http.ResponseWriter, r *http.Request) {
	defer r.Body.Close()

	var req askRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		writeJSON(w, http.StatusBadRequest, ErrorResponse{Error: "invalid_request"})
		return
	}

	queryTrimmed := strings.TrimSpace(req.Query)
	length := utf8.RuneCountInString(queryTrimmed)
	if length == 0 || length > 1000 {
		writeJSON(w, http.StatusBadRequest, ErrorResponse{Error: "message_must_be_between_1_and_1000_characters"})
		return
	}

	sessionID, err := resolveSessionID(r.Header.Get("X-Session-ID"))
	if err != nil {
		writeJSON(w, http.StatusBadRequest, ErrorResponse{Error: "invalid_session_id_format"})
		return
	}

	if err := h.repo.CreateSession(r.Context(), sessionID); err != nil {
		log.Printf("ERROR: failed to create session: %v", err)
		writeJSON(w, http.StatusInternalServerError, ErrorResponse{Error: "internal_error"})
		return
	}

	history, _ := h.repo.GetHistory(r.Context(), sessionID, h.historyLimit, 0)
	testResultsBytes, _ := h.repo.GetTestResults(r.Context(), sessionID)

	mlHistory := make([]llm.ChatMessage, len(history))
	for i, msg := range history {
		mlHistory[i] = llm.ChatMessage{Role: msg.Role, Content: msg.Content}
	}

	var testResults json.RawMessage
	if len(testResultsBytes) > 0 {
		testResults = json.RawMessage(testResultsBytes)
	}

	mlReq := llm.MLContract{
		SessionID:   sessionID.String(),
		UserMessage: queryTrimmed,
		ChatHistory: mlHistory,
		TestResults: testResults,
	}

	w.Header().Set("Content-Type", "text/event-stream")
	w.Header().Set("Cache-Control", "no-cache")
	w.Header().Set("Connection", "keep-alive")
	w.Header().Set("X-Session-ID", sessionID.String())

	flusher, ok := w.(http.Flusher)
	if !ok {
		writeJSON(w, http.StatusInternalServerError, ErrorResponse{Error: "streaming_unsupported"})
		return
	}

	chunkChan := make(chan string)
	errChan := make(chan error, 1)
	var fullResponse strings.Builder
	var currentSources []map[string]any
	savedToDB := false

	go func() {
		errChan <- h.llmService.GenerateStream(r.Context(), mlReq, chunkChan)
	}()

	for {
		select {
		case <-r.Context().Done():
			log.Printf("client disconnected (session=%s)", sessionID)
			sourcesRaw := marshalSources(currentSources)
			if !savedToDB {
				_ = h.repo.AddMessage(context.Background(), sessionID, "user", queryTrimmed, "", nil)
			}
			if fullResponse.Len() > 0 {
				_ = h.repo.AddMessage(context.Background(), sessionID, "assistant", fullResponse.String(), "", sourcesRaw)
			}
			return

		case chunk, ok := <-chunkChan:
			if !ok {
				chunkChan = nil
				continue
			}

			switch {
			case strings.HasPrefix(chunk, "[META]"):
				metaJSON := strings.TrimPrefix(chunk, "[META]")
				var meta struct {
					RewrittenQuery string `json:"rewritten_query"`
					Route          string `json:"route"`
				}
				if err := json.Unmarshal([]byte(metaJSON), &meta); err == nil && !savedToDB {
					if err := h.repo.AddMessage(context.Background(), sessionID, "user", queryTrimmed, meta.RewrittenQuery, nil); err != nil {
						log.Printf("ERROR: failed to save user message: %v", err)
					}
					savedToDB = true
					log.Printf("route=%s rewritten=%q", meta.Route, meta.RewrittenQuery)
				}

			case strings.HasPrefix(chunk, "[ACTION]"):
				actionJSON := strings.TrimPrefix(chunk, "[ACTION]")
				var action struct {
					Status string `json:"status"`
				}
				if err := json.Unmarshal([]byte(actionJSON), &action); err == nil {
					sendSSE(w, flusher, map[string]string{"action": action.Status})
				}

			case strings.HasPrefix(chunk, "[SOURCES]"):
				sourcesJSON := strings.TrimPrefix(chunk, "[SOURCES]")
				if err := json.Unmarshal([]byte(sourcesJSON), &currentSources); err == nil {
					sendSSE(w, flusher, map[string]any{"sources": currentSources})
				}

			default:
				fullResponse.WriteString(chunk)
				sendSSE(w, flusher, map[string]string{"chunk": chunk})
			}

		case err := <-errChan:
			sourcesRaw := marshalSources(currentSources)
			if !savedToDB {
				_ = h.repo.AddMessage(context.Background(), sessionID, "user", queryTrimmed, "", nil)
			}
			if err != nil && fullResponse.Len() == 0 {
				log.Printf("ERROR: ML service failed: %v", err)
				sendSSE(w, flusher, map[string]string{"error": "internal error"})
				return
			}
			if fullResponse.Len() > 0 {
				if err := h.repo.AddMessage(context.Background(), sessionID, "assistant", fullResponse.String(), "", sourcesRaw); err != nil {
					log.Printf("ERROR: failed to save assistant message: %v", err)
				}
			}
			return
		}
	}
}

func (h *ChatHandler) HandleHistory(w http.ResponseWriter, r *http.Request) {
	sessionHeader := r.Header.Get("X-Session-ID")
	if sessionHeader == "" {
		writeJSON(w, http.StatusOK, []any{})
		return
	}

	sessionID, err := uuid.Parse(sessionHeader)
	if err != nil {
		writeJSON(w, http.StatusBadRequest, ErrorResponse{Error: "invalid_session_id"})
		return
	}

	offsetStr := r.URL.Query().Get("offset")
	offset, _ := strconv.Atoi(offsetStr)

	limit := h.historyLimit
	if limitStr := r.URL.Query().Get("limit"); limitStr != "" {
		if parsed, err := strconv.Atoi(limitStr); err == nil && parsed > 0 && parsed <= 100 {
			limit = parsed
		}
	}

	history, err := h.repo.GetHistory(r.Context(), sessionID, limit, offset)
	if err != nil {
		log.Printf("ERROR: failed to get history for session %s: %v", sessionID, err)
		writeJSON(w, http.StatusInternalServerError, ErrorResponse{Error: "failed_to_load_history"})
		return
	}
	if history == nil {
		history = []storage.Message{}
	}
	writeJSON(w, http.StatusOK, history)
}

func (h *ChatHandler) HandleSuggestions(w http.ResponseWriter, r *http.Request) {
	const defaultCount = 4
	queries, err := h.repo.GetRecentUserQueries(r.Context(), defaultCount)
	if err != nil {
		log.Printf("ERROR: failed to get suggestions: %v", err)
		writeJSON(w, http.StatusInternalServerError, ErrorResponse{Error: "db_error"})
		return
	}
	if queries == nil {
		queries = []string{}
	}
	writeJSON(w, http.StatusOK, queries)
}

func resolveSessionID(header string) (uuid.UUID, error) {
	if header == "" {
		return uuid.New(), nil
	}
	return uuid.Parse(header)
}

func marshalSources(sources []map[string]any) json.RawMessage {
	if len(sources) == 0 {
		return nil
	}
	b, _ := json.Marshal(sources)
	return b
}

func sendSSE(w http.ResponseWriter, f http.Flusher, data any) {
	b, _ := json.Marshal(data)
	fmt.Fprintf(w, "data: %s\n\n", b)
	f.Flush()
}
