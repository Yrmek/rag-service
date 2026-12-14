package handlers

import (
	"encoding/json"
	"log"
	"net/http"

	"github.com/Yrmek/rag-service/backend/internal/storage"
	"github.com/google/uuid"
)

type testOption struct {
	ID      string         `json:"id"`
	Text    string         `json:"text"`
	Weights map[string]int `json:"-"`
}

type testQuestion struct {
	ID      string       `json:"id"`
	Text    string       `json:"text"`
	Options []testOption `json:"options"`
}

var testMatrix = []testQuestion{
	{
		ID: "q1", Text: "Какая деятельность вам ближе?",
		Options: []testOption{
			{ID: "o1", Text: "Решение сложных алгоритмических задач", Weights: map[string]int{"math_score": 20, "communication": 0}},
			{ID: "o2", Text: "Организация работы команды и презентации", Weights: map[string]int{"math_score": 0, "communication": 20}},
		},
	},
	{
		ID: "q2", Text: "Как вы подходите к учебным проектам?",
		Options: []testOption{
			{ID: "o3", Text: "Анализирую данные и строю архитектуру", Weights: map[string]int{"analytical_score": 20, "creative_score": 0}},
			{ID: "o4", Text: "Придумываю нестандартные концепции", Weights: map[string]int{"analytical_score": 0, "creative_score": 20}},
		},
	},
	{
		ID: "q3", Text: "Ваш идеальный рабочий день?",
		Options: []testOption{
			{ID: "o5", Text: "Работа с базами данных, кодом или железом", Weights: map[string]int{"math_score": 10, "analytical_score": 10}},
			{ID: "o6", Text: "Дизайн интерфейсов, UX и генерация идей", Weights: map[string]int{"creative_score": 20, "communication": 5}},
		},
	},
}

type submitTestRequest struct {
	Answers map[string]string `json:"answers"`
}

type TestHandler struct {
	repo storage.ChatRepository
}

func NewTestHandler(repo storage.ChatRepository) *TestHandler {
	return &TestHandler{repo: repo}
}

func (h *TestHandler) HandleTestConfig(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, testMatrix)
}

func (h *TestHandler) HandleTestSubmit(w http.ResponseWriter, r *http.Request) {
	defer r.Body.Close()

	sessionHeader := r.Header.Get("X-Session-ID")
	var sessionID uuid.UUID
	var err error

	if sessionHeader == "" {
		sessionID = uuid.New()
		if err := h.repo.CreateSession(r.Context(), sessionID); err != nil {
			log.Printf("ERROR: failed to create session in test submit: %v", err)
			writeJSON(w, http.StatusInternalServerError, ErrorResponse{Error: "internal_error"})
			return
		}
	} else {
		sessionID, err = uuid.Parse(sessionHeader)
		if err != nil {
			writeJSON(w, http.StatusBadRequest, ErrorResponse{Error: "invalid_session_id"})
			return
		}
	}

	var req submitTestRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		writeJSON(w, http.StatusBadRequest, ErrorResponse{Error: "invalid_json"})
		return
	}

	if len(req.Answers) != len(testMatrix) {
		writeJSON(w, http.StatusBadRequest, ErrorResponse{Error: "incomplete_test_submission"})
		return
	}

	scores := map[string]int{
		"math_score":       0,
		"communication":    0,
		"analytical_score": 0,
		"creative_score":   0,
	}

	for _, question := range testMatrix {
		selectedOptID, exists := req.Answers[question.ID]
		if !exists {
			writeJSON(w, http.StatusBadRequest, ErrorResponse{Error: "missing_answer_for_question"})
			return
		}
		for _, opt := range question.Options {
			if opt.ID == selectedOptID {
				for skill, weight := range opt.Weights {
					scores[skill] += weight
				}
				break
			}
		}
	}

	var roles []string
	if scores["math_score"]+scores["analytical_score"] > 25 {
		roles = append(roles, "Backend Developer", "Data Scientist")
	}
	if scores["creative_score"] > 15 {
		roles = append(roles, "UX/UI Designer", "Frontend Developer")
	}
	if scores["communication"] > 15 {
		roles = append(roles, "Product Manager", "System Analyst")
	}

	finalResult := map[string]any{
		"scores":          scores,
		"preferred_roles": roles,
	}
	resultBytes, _ := json.Marshal(finalResult)

	if err := h.repo.UpdateTestResults(r.Context(), sessionID, resultBytes); err != nil {
		log.Printf("ERROR: failed to update test results: %v", err)
		writeJSON(w, http.StatusInternalServerError, ErrorResponse{Error: "db_error"})
		return
	}

	w.Header().Set("X-Session-ID", sessionID.String())
	writeJSON(w, http.StatusOK, map[string]string{"status": "success"})
}
