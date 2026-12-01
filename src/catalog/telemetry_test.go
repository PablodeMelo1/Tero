package main

import (
	"encoding/json"
	"io"
	"log/slog"
	"net/http/httptest"
	"os"
	"strings"
	"testing"

	"retail-store/telemetry"

	"github.com/gin-gonic/gin"
)

func TestTelemetryUsesTemplatesAndHidesPrivateData(t *testing.T) {
	previousOutput, previousLogger := os.Stdout, slog.Default()
	reader, writer, err := os.Pipe()
	if err != nil {
		t.Fatal(err)
	}
	os.Stdout = writer
	t.Cleanup(func() {
		os.Stdout = previousOutput
		slog.SetDefault(previousLogger)
		reader.Close()
		writer.Close()
	})
	t.Setenv("TERO_ENVIRONMENT", "prod")
	telemetry.Configure("catalog")
	router := gin.New()
	router.Use(telemetry.RequestLog())
	router.GET("/catalog/products/:id", func(c *gin.Context) { c.Status(200) })
	router.GET("/failure/:id", func(c *gin.Context) { panic("private-panic") })
	router.GET("/health", func(c *gin.Context) { c.Status(200) })
	for _, path := range []string{"/catalog/products/private?token=private", "/failure/private", "/private", "/health"} {
		request := httptest.NewRequest("GET", path, nil)
		request.Header.Set("Authorization", "private")
		router.ServeHTTP(httptest.NewRecorder(), request)
	}
	writer.Close()
	data, err := io.ReadAll(reader)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(data), "private") {
		t.Fatal("telemetry exposed request or panic input")
	}
	requests := 0
	for _, line := range strings.Split(strings.TrimSpace(string(data)), "\n") {
		var record map[string]interface{}
		if err := json.Unmarshal([]byte(line), &record); err != nil {
			t.Fatal(err)
		}
		if record["service"] != "catalog" || record["environment"] != "prod" || record["timestamp"] == nil {
			t.Fatal("missing structured identity", record)
		}
		if record["event"] == "http_request" {
			requests++
			if record["duration_ms"].(float64) < 0 {
				t.Fatal("negative duration")
			}
			if record["route"] == "/failure/:id" && (record["status"] != float64(500) || record["severity"] != "ERROR") {
				t.Fatal("panic was not recorded as a safe failure", record)
			}
		}
	}
	if requests != 3 {
		t.Fatalf("expected three requests without health: %d", requests)
	}
}
