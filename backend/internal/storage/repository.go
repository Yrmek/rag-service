package storage

import (
	"context"
	"encoding/json"
	"time"

	"github.com/google/uuid"
)

type Message struct {
	Role      string          `json:"role"`
	Content   string          `json:"content"`
	Sources   json.RawMessage `json:"sources,omitempty"`
	CreatedAt time.Time       `json:"created_at"`
}

type RoadmapDate struct {
	ID          int    `json:"id"`
	EventDate   string `json:"event_date"` // YYYY-MM-DD
	Title       string `json:"title"`
	Description string `json:"description"`
}

type AdmissionScore struct {
	ID         int       `json:"id"`
	RecordedAt time.Time `json:"recorded_at"`
	Year       int       `json:"year"`
	Program    string    `json:"program"`
	BudgetMin  *int      `json:"budget_min"`
	PaidMin    *int      `json:"paid_min"`
}

type UnansweredQuestion struct {
	SessionID string   `json:"session_id"`
	Query     string   `json:"query"`
	Rewritten string   `json:"rewritten"`
	RagScore  *float64 `json:"rag_score"`
	Route     string   `json:"route"`
	RagSubs   []string `json:"rag_subs"`
	WebSubs   []string `json:"web_subs"`
}

type ChatRepository interface {
	CreateSession(ctx context.Context, sessionID uuid.UUID) error
	AddMessage(ctx context.Context, sessionID uuid.UUID, role, content, searchQuery string, sources json.RawMessage) error
	GetHistory(ctx context.Context, sessionID uuid.UUID, limit int, offset int) ([]Message, error)
	CleanOldSessions(ctx context.Context, ttlDays int) (int64, error)
	GetTestResults(ctx context.Context, sessionID uuid.UUID) ([]byte, error)
	UpdateTestResults(ctx context.Context, sessionID uuid.UUID, results []byte) error

	GetRecentUserQueries(ctx context.Context, limit int) ([]string, error)

	GetRoadmapDates(ctx context.Context) ([]RoadmapDate, error)
	AddRoadmapDate(ctx context.Context, date RoadmapDate) error
	DeleteRoadmapDate(ctx context.Context, id int) error

	GetAdmissionScoresByYear(ctx context.Context) ([]AdmissionScore, error)
	GetAdmissionScoresByTimeSeries(ctx context.Context, year int, scale string) ([]AdmissionScore, error)
	SaveUnansweredQuestion(ctx context.Context, q UnansweredQuestion) (int, error)
}
