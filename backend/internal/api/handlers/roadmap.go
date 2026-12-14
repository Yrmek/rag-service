package handlers

import (
	"encoding/json"
	"net/http"
	"strconv"

	"github.com/Yrmek/rag-service/backend/internal/storage"
)

type RoadmapHandler struct {
	repo storage.ChatRepository
}

func NewRoadmapHandler(repo storage.ChatRepository) *RoadmapHandler {
	return &RoadmapHandler{repo: repo}
}

func (h *RoadmapHandler) HandleGet(w http.ResponseWriter, r *http.Request) {
	dates, err := h.repo.GetRoadmapDates(r.Context())
	if err != nil {
		writeJSON(w, http.StatusInternalServerError, ErrorResponse{Error: "db_error"})
		return
	}
	if dates == nil {
		dates = []storage.RoadmapDate{}
	}
	writeJSON(w, http.StatusOK, dates)
}

func (h *RoadmapHandler) HandleAdd(w http.ResponseWriter, r *http.Request) {
	defer r.Body.Close()

	var req storage.RoadmapDate
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		writeJSON(w, http.StatusBadRequest, ErrorResponse{Error: "invalid_json"})
		return
	}
	if err := h.repo.AddRoadmapDate(r.Context(), req); err != nil {
		writeJSON(w, http.StatusInternalServerError, ErrorResponse{Error: "db_error"})
		return
	}
	writeJSON(w, http.StatusOK, map[string]string{"status": "success"})
}

func (h *RoadmapHandler) HandleDelete(w http.ResponseWriter, r *http.Request) {
	idStr := r.PathValue("id")
	id, err := strconv.Atoi(idStr)
	if err != nil {
		writeJSON(w, http.StatusBadRequest, ErrorResponse{Error: "invalid_id"})
		return
	}
	if err := h.repo.DeleteRoadmapDate(r.Context(), id); err != nil {
		writeJSON(w, http.StatusInternalServerError, ErrorResponse{Error: "db_error"})
		return
	}
	writeJSON(w, http.StatusOK, map[string]string{"status": "success"})
}
