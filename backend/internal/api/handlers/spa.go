package handlers

import (
	"net/http"
	"os"
	"path/filepath"
)

type SPAHandler struct {
	staticDir  string
	fileServer http.Handler
}

func NewSPAHandler(staticDir string) *SPAHandler {
	return &SPAHandler{
		staticDir:  staticDir,
		fileServer: http.FileServer(http.Dir(staticDir)),
	}
}

func (s *SPAHandler) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	cleanPath := filepath.Clean("/" + r.URL.Path)
	fullPath := filepath.Join(s.staticDir, cleanPath)
	if _, err := os.Stat(fullPath); os.IsNotExist(err) {
		http.ServeFile(w, r, filepath.Join(s.staticDir, "index.html"))
		return
	}
	s.fileServer.ServeHTTP(w, r)
}
