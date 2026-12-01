package main

import (
	"fmt"
	"log/slog"
	"net/http"
	"os"
	"strings"
	"time"

	"retail-store/telemetry"

	"github.com/gin-gonic/gin"
	"github.com/google/uuid"
	ginprometheus "github.com/zsais/go-gin-prometheus"
	"gorm.io/driver/postgres"
	"gorm.io/gorm"
	"gorm.io/gorm/logger"
)

type ShippingAddress struct {
	FirstName string `json:"firstName"`
	LastName  string `json:"lastName"`
	Email     string `json:"email"`
	Address1  string `json:"address1"`
	Address2  string `json:"address2"`
	City      string `json:"city"`
	State     string `json:"state"`
	ZipCode   string `json:"zipCode"`
}

type OrderItem struct {
	ID        uint   `json:"-"         gorm:"primaryKey;autoIncrement"`
	OrderID   string `json:"-"         gorm:"column:order_id;index"`
	ProductID string `json:"productId" gorm:"column:product_id"`
	Name      string `json:"name"      gorm:"column:name"`
	Quantity  int    `json:"quantity"`
	UnitCost  int    `json:"price"     gorm:"column:unit_cost"`
	TotalCost int    `json:"totalCost" gorm:"column:total_cost"`
}

type Order struct {
	ID        string      `json:"id"          gorm:"primaryKey"`
	CreatedAt time.Time   `json:"createdDate"`
	FirstName string      `json:"firstName"   gorm:"column:first_name"`
	LastName  string      `json:"lastName"    gorm:"column:last_name"`
	Email     string      `json:"email"`
	Address1  string      `json:"address1"    gorm:"column:address1"`
	Address2  string      `json:"address2"    gorm:"column:address2"`
	City      string      `json:"city"`
	State     string      `json:"state"`
	ZipCode   string      `json:"zipCode"     gorm:"column:zip_code"`
	Items     []OrderItem `json:"items"       gorm:"foreignKey:OrderID"`
}

type CreateOrderRequest struct {
	ShippingAddress ShippingAddress `json:"shippingAddress"`
	Items           []OrderItem     `json:"items"`
}

var db *gorm.DB

func main() {
	if len(os.Args) == 2 && os.Args[1] == "--healthcheck" {
		port := os.Getenv("PORT")
		if port == "" {
			port = "8080"
		}
		if !checkHealth("http://127.0.0.1:" + port + "/health") {
			os.Exit(1)
		}
		return
	}
	telemetry.Configure("orders")
	dsn := buildDSN()

	var err error
	for i := 0; i < 6; i++ {
		db, err = gorm.Open(postgres.Open(dsn), &gorm.Config{Logger: logger.Default.LogMode(logger.Silent)})
		if err == nil {
			break
		}
		slog.Warn("database_retry")
		time.Sleep(5 * time.Second)
	}
	if err != nil {
		telemetry.Fatal("database_connection_failed")
	}

	if err := db.AutoMigrate(&Order{}, &OrderItem{}); err != nil {
		telemetry.Fatal("database_migration_failed")
	}

	r := gin.New()
	r.Use(telemetry.RequestLog())

	p := ginprometheus.NewPrometheus("gin")
	p.Use(r)

	r.GET("/health", func(c *gin.Context) {
		c.String(http.StatusOK, "OK")
	})

	r.GET("/orders", listOrders)
	r.POST("/orders", createOrder)

	port := getEnv("PORT", "8080")
	if err := r.Run(":" + port); err != nil {
		telemetry.Fatal("http_listen_failed")
	}
}

func createOrder(c *gin.Context) {
	var req CreateOrderRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"error": err.Error()})
		return
	}

	order := Order{
		ID:        uuid.New().String(),
		CreatedAt: time.Now(),
		FirstName: req.ShippingAddress.FirstName,
		LastName:  req.ShippingAddress.LastName,
		Email:     req.ShippingAddress.Email,
		Address1:  req.ShippingAddress.Address1,
		Address2:  req.ShippingAddress.Address2,
		City:      req.ShippingAddress.City,
		State:     req.ShippingAddress.State,
		ZipCode:   req.ShippingAddress.ZipCode,
	}

	for i := range req.Items {
		req.Items[i].OrderID = order.ID
		req.Items[i].TotalCost = req.Items[i].UnitCost * req.Items[i].Quantity
	}
	order.Items = req.Items

	if err := db.Create(&order).Error; err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"error": err.Error()})
		return
	}

	c.JSON(http.StatusCreated, order)
}

func listOrders(c *gin.Context) {
	var orders []Order
	db.Preload("Items").Order("created_at desc").Find(&orders)
	c.JSON(http.StatusOK, orders)
}

func buildDSN() string {
	endpoint := getEnv("RETAIL_ORDERS_PERSISTENCE_ENDPOINT", "localhost:5432")
	host, port := endpoint, "5432"
	if idx := strings.LastIndex(endpoint, ":"); idx >= 0 {
		host = endpoint[:idx]
		port = endpoint[idx+1:]
	}
	return fmt.Sprintf(
		"host=%s port=%s user=%s password=%s dbname=%s sslmode=disable",
		host, port,
		getEnv("RETAIL_ORDERS_PERSISTENCE_USERNAME", "retail_user"),
		os.Getenv("RETAIL_ORDERS_PERSISTENCE_PASSWORD"),
		getEnv("RETAIL_ORDERS_PERSISTENCE_NAME", "orders"),
	)
}

func getEnv(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}

// checkHealth supports container probes without a shell or an extra HTTP client binary.
func checkHealth(endpoint string) bool {
	response, err := (&http.Client{Timeout: 4 * time.Second}).Get(endpoint)
	if err != nil {
		return false
	}
	defer response.Body.Close()
	return response.StatusCode == http.StatusOK
}
