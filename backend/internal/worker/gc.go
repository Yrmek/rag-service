package worker

import (
	"context"
	"log"
	"time"

	"github.com/Yrmek/rag-service/backend/internal/storage"
)

func StartSessionGC(ctx context.Context, repo storage.ChatRepository, intervalHours, ttlDays int) {
	ticker := time.NewTicker(time.Duration(intervalHours) * time.Hour)
	log.Printf("session GC started (interval=%dh, ttl=%dd)", intervalHours, ttlDays)

	go func() {
		for {
			select {
			case <-ctx.Done():
				ticker.Stop()
				return
			case <-ticker.C:
				gcCtx, cancel := context.WithTimeout(context.Background(), 2*time.Minute)
				deletedCount, err := repo.CleanOldSessions(gcCtx, ttlDays)
				cancel()

				if err != nil {
					log.Printf("session GC error: %v", err)
				} else if deletedCount > 0 {
					log.Printf("session GC deleted %d expired sessions", deletedCount)
				}
			}
		}
	}()
}
