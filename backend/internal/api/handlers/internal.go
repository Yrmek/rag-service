package handlers

import (
	"encoding/json"
	"log"
	"net/http"
	"strings"

	"github.com/Yrmek/rag-service/backend/internal/storage"
)

type InternalHandler struct {
	repo storage.ChatRepository
}

func NewInternalHandler(repo storage.ChatRepository) *InternalHandler {
	return &InternalHandler{repo: repo}
}

func (h *InternalHandler) HandleUnanswered(w http.ResponseWriter, r *http.Request) {
	defer r.Body.Close()

	var req storage.UnansweredQuestion
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		writeJSON(w, http.StatusBadRequest, ErrorResponse{Error: "invalid_body"})
		return
	}

	if strings.TrimSpace(req.Query) == "" {
		writeJSON(w, http.StatusBadRequest, ErrorResponse{Error: "query_is_required"})
		return
	}

	id, err := h.repo.SaveUnansweredQuestion(r.Context(), req)
	if err != nil {
		log.Printf("ERROR: failed to save unanswered question: %v", err)
		writeJSON(w, http.StatusInternalServerError, ErrorResponse{Error: "internal_error"})
		return
	}

	writeJSON(w, http.StatusCreated, CreatedResponse{ID: id})
}
