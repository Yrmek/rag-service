package router

import (
	"net/http"

	"github.com/Yrmek/rag-service/backend/internal/api/handlers"
	"github.com/Yrmek/rag-service/backend/internal/api/middleware"
	"github.com/Yrmek/rag-service/backend/internal/llm"
	"github.com/Yrmek/rag-service/backend/internal/storage"
)

type Config struct {
	LLMService    llm.Service
	Repo          storage.ChatRepository
	StaticDir     string
	HistoryLimit  int
	InternalToken string
}

func New(cfg Config) http.Handler {
	mux := http.NewServeMux()

	health := handlers.NewHealthHandler()
	mux.HandleFunc("GET /health", health.HandleHealth)

	chat := handlers.NewChatHandler(cfg.LLMService, cfg.Repo, cfg.HistoryLimit)
	mux.HandleFunc("POST /api/v1/ask", chat.HandleAsk)
	mux.HandleFunc("GET /api/v1/history", chat.HandleHistory)
	mux.HandleFunc("GET /api/v1/suggestions", chat.HandleSuggestions)

	test := handlers.NewTestHandler(cfg.Repo)
	mux.HandleFunc("GET /api/v1/test/config", test.HandleTestConfig)
	mux.HandleFunc("POST /api/v1/test/submit", test.HandleTestSubmit)

	roadmap := handlers.NewRoadmapHandler(cfg.Repo)
	mux.HandleFunc("GET /api/v1/roadmap", roadmap.HandleGet)
	mux.HandleFunc("POST /api/v1/roadmap", roadmap.HandleAdd)
	mux.HandleFunc("DELETE /api/v1/roadmap/{id}", roadmap.HandleDelete)

	scores := handlers.NewScoresHandler(cfg.Repo)
	mux.HandleFunc("GET /api/v1/scores/yearly", scores.HandleGetYearly)
	mux.HandleFunc("GET /api/v1/scores/timeseries", scores.HandleGetTimeSeries)

	internalAuth := middleware.InternalAuth(cfg.InternalToken)
	internal := handlers.NewInternalHandler(cfg.Repo)
	mux.Handle("POST /internal/unanswered", internalAuth(http.HandlerFunc(internal.HandleUnanswered)))

	spa := handlers.NewSPAHandler(cfg.StaticDir)
	mux.Handle("/", spa)

	return mux
}
