package storage

import (
	"context"
	"database/sql"
	"encoding/json"
	"fmt"

	"github.com/google/uuid"
	_ "github.com/lib/pq"
)

type PostgresRepository struct {
	db *sql.DB
}

func NewPostgresRepository(dsn string) (*PostgresRepository, error) {
	db, err := sql.Open("postgres", dsn)
	if err != nil {
		return nil, fmt.Errorf("failed to open db: %w", err)
	}
	if err := db.Ping(); err != nil {
		return nil, fmt.Errorf("failed to ping db: %w", err)
	}
	return &PostgresRepository{db: db}, nil
}

func (r *PostgresRepository) CreateSession(ctx context.Context, sessionID uuid.UUID) error {
	query := `INSERT INTO sessions (id) VALUES ($1) ON CONFLICT (id) DO NOTHING`
	_, err := r.db.ExecContext(ctx, query, sessionID)
	return err
}

func (r *PostgresRepository) AddMessage(ctx context.Context, sessionID uuid.UUID, role, content, searchQuery string, sources json.RawMessage) error {
	query := `INSERT INTO messages (session_id, role, content, search_query, sources) VALUES ($1, $2, $3, NULLIF($4, ''), $5)`
	_, err := r.db.ExecContext(ctx, query, sessionID, role, content, searchQuery, sources)
	return err
}

func (r *PostgresRepository) GetHistory(ctx context.Context, sessionID uuid.UUID, limit int, offset int) ([]Message, error) {
	query := `
		SELECT role, content, sources, created_at
		FROM (
			SELECT role, content, sources, created_at
			FROM messages
			WHERE session_id = $1
			ORDER BY created_at DESC
			LIMIT $2 OFFSET $3
		) AS sub
		ORDER BY created_at ASC`

	rows, err := r.db.QueryContext(ctx, query, sessionID, limit, offset)
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	var history []Message
	for rows.Next() {
		var m Message
		var sourcesRaw sql.NullString
		if err := rows.Scan(&m.Role, &m.Content, &sourcesRaw, &m.CreatedAt); err != nil {
			return nil, err
		}
		if sourcesRaw.Valid {
			m.Sources = json.RawMessage(sourcesRaw.String)
		}
		history = append(history, m)
	}
	return history, nil
}

func (r *PostgresRepository) CleanOldSessions(ctx context.Context, ttlDays int) (int64, error) {
	query := `DELETE FROM sessions WHERE created_at < NOW() - INTERVAL '1 day' * $1`
	res, err := r.db.ExecContext(ctx, query, ttlDays)
	if err != nil {
		return 0, err
	}
	return res.RowsAffected()
}

func (r *PostgresRepository) GetTestResults(ctx context.Context, sessionID uuid.UUID) ([]byte, error) {
	var results []byte
	err := r.db.QueryRowContext(ctx, "SELECT test_results FROM sessions WHERE id = $1", sessionID).Scan(&results)
	if err == sql.ErrNoRows {
		return nil, nil
	}
	return results, err
}

func (r *PostgresRepository) UpdateTestResults(ctx context.Context, sessionID uuid.UUID, results []byte) error {
	query := `UPDATE sessions SET test_results = $1 WHERE id = $2`
	_, err := r.db.ExecContext(ctx, query, results, sessionID)
	return err
}

func (r *PostgresRepository) GetRoadmapDates(ctx context.Context) ([]RoadmapDate, error) {
	query := `SELECT id, to_char(event_date, 'YYYY-MM-DD'), title, description FROM roadmap_dates ORDER BY event_date ASC`
	rows, err := r.db.QueryContext(ctx, query)
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	var dates []RoadmapDate
	for rows.Next() {
		var d RoadmapDate
		if err := rows.Scan(&d.ID, &d.EventDate, &d.Title, &d.Description); err != nil {
			return nil, err
		}
		dates = append(dates, d)
	}
	return dates, nil
}

func (r *PostgresRepository) AddRoadmapDate(ctx context.Context, date RoadmapDate) error {
	query := `INSERT INTO roadmap_dates (event_date, title, description) VALUES ($1, $2, $3)`
	_, err := r.db.ExecContext(ctx, query, date.EventDate, date.Title, date.Description)
	return err
}

func (r *PostgresRepository) DeleteRoadmapDate(ctx context.Context, id int) error {
	query := `DELETE FROM roadmap_dates WHERE id = $1`
	_, err := r.db.ExecContext(ctx, query, id)
	return err
}

func (r *PostgresRepository) GetRecentUserQueries(ctx context.Context, limit int) ([]string, error) {
	query := `
		SELECT search_query
		FROM (
			SELECT DISTINCT ON (search_query) search_query, created_at
			FROM messages
			WHERE role = 'user'
			  AND search_query IS NOT NULL
			  AND search_query <> ''
			ORDER BY search_query, created_at DESC
		) AS deduped
		ORDER BY created_at DESC
		LIMIT $1`

	rows, err := r.db.QueryContext(ctx, query, limit)
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	var queries []string
	for rows.Next() {
		var q string
		if err := rows.Scan(&q); err != nil {
			return nil, err
		}
		queries = append(queries, q)
	}
	return queries, rows.Err()
}

func (r *PostgresRepository) GetAdmissionScoresByYear(ctx context.Context) ([]AdmissionScore, error) {
	query := `
		SELECT id, created_at, year, program, budget_min, paid_min
		FROM admission_scores_yearly
		ORDER BY year, program`
	return r.scanScores(ctx, query)
}

func (r *PostgresRepository) GetAdmissionScoresByTimeSeries(ctx context.Context, year int, scale string) ([]AdmissionScore, error) {
	var query string
	switch scale {
	case "hourly":
		query = `
			SELECT id, recorded_at, year, program, budget_min, paid_min
			FROM admission_scores_snapshots
			WHERE year = $1
			ORDER BY program, recorded_at ASC`
	case "daily":
		query = `
			SELECT DISTINCT ON (DATE(recorded_at), program)
			    id, recorded_at, year, program, budget_min, paid_min
			FROM admission_scores_snapshots
			WHERE year = $1
			ORDER BY DATE(recorded_at), program, recorded_at DESC`
	case "weekly":
		query = `
			SELECT DISTINCT ON (DATE_TRUNC('week', recorded_at), program)
			    id, recorded_at, year, program, budget_min, paid_min
			FROM admission_scores_snapshots
			WHERE year = $1
			ORDER BY DATE_TRUNC('week', recorded_at), program, recorded_at DESC`
	default:
		return nil, fmt.Errorf("invalid scale: %s", scale)
	}
	return r.scanScores(ctx, query, year)
}

func (r *PostgresRepository) scanScores(ctx context.Context, query string, args ...any) ([]AdmissionScore, error) {
	rows, err := r.db.QueryContext(ctx, query, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	var out []AdmissionScore
	for rows.Next() {
		var s AdmissionScore
		if err := rows.Scan(&s.ID, &s.RecordedAt, &s.Year, &s.Program, &s.BudgetMin, &s.PaidMin); err != nil {
			return nil, err
		}
		out = append(out, s)
	}
	return out, rows.Err()
}

func (r *PostgresRepository) SaveUnansweredQuestion(ctx context.Context, q UnansweredQuestion) (int, error) {
	var ragSubsJSON, webSubsJSON []byte
	var err error

	if len(q.RagSubs) > 0 {
		ragSubsJSON, err = json.Marshal(q.RagSubs)
		if err != nil {
			return 0, fmt.Errorf("failed to marshal rag_subs: %w", err)
		}
	}
	if len(q.WebSubs) > 0 {
		webSubsJSON, err = json.Marshal(q.WebSubs)
		if err != nil {
			return 0, fmt.Errorf("failed to marshal web_subs: %w", err)
		}
	}

	query := `
		INSERT INTO unanswered_questions
		(session_id, query, rewritten, rag_score, route, rag_subs, web_subs)
		VALUES ($1, $2, $3, $4, $5, $6, $7)
		RETURNING id`

	var id int
	err = r.db.QueryRowContext(ctx, query,
		q.SessionID,
		q.Query,
		q.Rewritten,
		q.RagScore,
		q.Route,
		ragSubsJSON,
		webSubsJSON,
	).Scan(&id)
	if err != nil {
		return 0, err
	}

	return id, nil
}
