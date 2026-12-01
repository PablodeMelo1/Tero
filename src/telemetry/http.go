package telemetry

import (
	"context"
	"log/slog"
	"os"
	"time"

	"github.com/gin-gonic/gin"
)

// Configure installs the common JSON schema for application and standard logs.
func Configure(service string) {
	if os.Getenv("GIN_MODE") == "" {
		gin.SetMode(gin.ReleaseMode)
	}
	environment := os.Getenv("TERO_ENVIRONMENT")
	if environment == "" {
		environment = "local"
	}
	handler := slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{
		ReplaceAttr: func(_ []string, attribute slog.Attr) slog.Attr {
			switch attribute.Key {
			case slog.TimeKey:
				attribute.Key = "timestamp"
			case slog.LevelKey:
				attribute.Key = "severity"
			case slog.MessageKey:
				attribute.Key = "event"
			}
			return attribute
		},
	})
	slog.SetDefault(slog.New(handler).With("service", service, "environment", environment))
}

// Fatal reports an initialization failure before terminating the process.
func Fatal(event string) {
	slog.Error(event)
	os.Exit(1)
}

// RequestLog records templates, never URLs, SQL, headers or panic payloads.
func RequestLog() gin.HandlerFunc {
	return func(c *gin.Context) {
		start := time.Now()
		defer func() {
			if recover() != nil {
				c.AbortWithStatus(500)
				slog.Error("request_panic")
			}
			route := c.FullPath()
			if route == "/health" || route == "/metrics" {
				return
			}
			if route == "" {
				route = "/unmatched"
			}
			status := c.Writer.Status()
			level := slog.LevelInfo
			if status >= 500 {
				level = slog.LevelError
			} else if status >= 400 {
				level = slog.LevelWarn
			}
			method := c.Request.Method
			switch method {
			case "GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS":
			default:
				method = "OTHER"
			}
			slog.Log(context.Background(), level, "http_request", "method", method,
				"route", route, "status", status, "duration_ms", float64(time.Since(start).Microseconds())/1000)
		}()
		c.Next()
	}
}
