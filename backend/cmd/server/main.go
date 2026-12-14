package main

import (
	"context"
	"log"
	"net/http"
	"os"
	"strconv"
	"time"

	"github.com/joho/godotenv"

	"github.com/Yrmek/rag-service/backend/internal/api/router"
	"github.com/Yrmek/rag-service/backend/internal/llm"
	"github.com/Yrmek/rag-service/backend/internal/storage"
	"github.com/Yrmek/rag-service/backend/internal/worker"
)

func main() {
	if err := godotenv.Load(); err != nil {
		log.Println("No .env file found, using environment variables")
	}

	port := envString("HTTP_PORT", "8082")
	staticDir := envString("STATIC_DIR", "./static")
	dbURL := os.Getenv("DATABASE_URL")

	repo, err := storage.NewPostgresRepository(dbURL)
	if err != nil {
		log.Fatalf("failed to connect to PostgreSQL: %v", err)
	}

	historyLimit := envInt("CHAT_HISTORY_LIMIT", 10)
	sessionTTL := envInt("SESSION_TTL_DAYS", 30)
	gcInterval := envInt("GC_INTERVAL_HOURS", 24)

	mlApiTimeout := envDuration("ML_API_TIMEOUT", 60*time.Second)
	mlApiUrl := os.Getenv("ML_API_URL")
	llmService := llm.NewMLApiService(mlApiUrl, mlApiTimeout)

	internalToken := os.Getenv("INTERNAL_API_TOKEN")
	if internalToken == "" {
		log.Println("WARNING: INTERNAL_API_TOKEN is not set, internal endpoints will return 401")
	}

	workerCtx, workerCancel := context.WithCancel(context.Background())
	defer workerCancel()
	worker.StartSessionGC(workerCtx, repo, gcInterval, sessionTTL)

	handler := router.New(router.Config{
		LLMService:    llmService,
		Repo:          repo,
		StaticDir:     staticDir,
		HistoryLimit:  historyLimit,
		InternalToken: internalToken,
	})

	log.Printf("listening on :%s (static: %s)", port, staticDir)
	if err := http.ListenAndServe(":"+port, handler); err != nil {
		log.Fatalf("server stopped: %v", err)
	}
}

func envString(key, defaultVal string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return defaultVal
}

func envInt(key string, defaultVal int) int {
	s := os.Getenv(key)
	if s == "" {
		return defaultVal
	}
	v, err := strconv.Atoi(s)
	if err != nil {
		log.Printf("invalid %s=%q, using default %d", key, s, defaultVal)
		return defaultVal
	}
	return v
}

func envDuration(key string, defaultVal time.Duration) time.Duration {
	s := os.Getenv(key)
	if s == "" {
		return defaultVal
	}
	v, err := time.ParseDuration(s)
	if err != nil {
		log.Printf("invalid %s=%q, using default %v", key, s, defaultVal)
		return defaultVal
	}
	return v
}
