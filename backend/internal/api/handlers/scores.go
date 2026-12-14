package handlers

import (
	"log"
	"net/http"
	"strconv"

	"github.com/Yrmek/rag-service/backend/internal/storage"
)

type ScoresHandler struct {
	repo storage.ChatRepository
}

func NewScoresHandler(repo storage.ChatRepository) *ScoresHandler {
	return &ScoresHandler{repo: repo}
}

func (h *ScoresHandler) HandleGetYearly(w http.ResponseWriter, r *http.Request) {
	scores, err := h.repo.GetAdmissionScoresByYear(r.Context())
	if err != nil {
		log.Printf("ERROR: failed to get yearly scores: %v", err)
		writeJSON(w, http.StatusInternalServerError, ErrorResponse{Error: "db_error"})
		return
	}
	if scores == nil {
		scores = []storage.AdmissionScore{}
	}
	writeJSON(w, http.StatusOK, scores)
}

func (h *ScoresHandler) HandleGetTimeSeries(w http.ResponseWriter, r *http.Request) {
	yearStr := r.URL.Query().Get("year")
	year, err := strconv.Atoi(yearStr)
	if err != nil || year < 2000 || year > 2100 {
		writeJSON(w, http.StatusBadRequest, ErrorResponse{Error: "invalid_year"})
		return
	}

	scale := r.URL.Query().Get("scale")
	if scale != "hourly" && scale != "daily" && scale != "weekly" {
		writeJSON(w, http.StatusBadRequest, ErrorResponse{Error: "invalid_scale"})
		return
	}

	scores, err := h.repo.GetAdmissionScoresByTimeSeries(r.Context(), year, scale)
	if err != nil {
		log.Printf("ERROR: failed to get %s scores: %v", scale, err)
		writeJSON(w, http.StatusInternalServerError, ErrorResponse{Error: "db_error"})
		return
	}
	if scores == nil {
		scores = []storage.AdmissionScore{}
	}
	writeJSON(w, http.StatusOK, scores)
}
