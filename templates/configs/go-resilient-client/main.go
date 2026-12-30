// Reference Go service & HTTP client guardrails (zero third-party dependencies).
// Demonstrates:
//  1. Sliding-window Retry Budget (caps retry amplification to prevent metastable storms).
//  2. Exponential backoff with Full Jitter bounded by caller context deadline.
//  3. Graceful SIGTERM drain with separate readiness flag (/readyz) and local liveness (/healthz).
package main

import (
	"context"
	"errors"
	"fmt"
	"math/rand"
	"net/http"
	"os"
	"os/signal"
	"sync"
	"sync/atomic"
	"syscall"
	"time"
)

// RetryBudget bounds retries to at most maxRatio of total requests plus minPerSec
// floor over a sliding window (default: 10% retry budget, 10s window).
type RetryBudget struct {
	mu           sync.Mutex
	window       time.Duration
	maxRatio     float64
	minRetries   int
	requestTimes []time.Time
	retryTimes   []time.Time
	nowFn        func() time.Time
}

func NewRetryBudget(window time.Duration, maxRatio float64, minRetries int) *RetryBudget {
	return &RetryBudget{
		window:     window,
		maxRatio:   maxRatio,
		minRetries: minRetries,
		nowFn:      time.Now,
	}
}

func (b *RetryBudget) pruneLocked(now time.Time) {
	cutoff := now.Add(-b.window)
	b.requestTimes = pruneBefore(b.requestTimes, cutoff)
	b.retryTimes = pruneBefore(b.retryTimes, cutoff)
}

func pruneBefore(ts []time.Time, cutoff time.Time) []time.Time {
	idx := 0
	for idx < len(ts) && ts[idx].Before(cutoff) {
		idx++
	}
	if idx == 0 {
		return ts
	}
	copy(ts, ts[idx:])
	return ts[:len(ts)-idx]
}

// RecordRequest logs a primary outbound attempt.
func (b *RetryBudget) RecordRequest() {
	b.mu.Lock()
	defer b.mu.Unlock()
	now := b.nowFn()
	b.pruneLocked(now)
	b.requestTimes = append(b.requestTimes, now)
}

// AllowRetry atomically checks and consumes one retry slot if within budget.
func (b *RetryBudget) AllowRetry() bool {
	b.mu.Lock()
	defer b.mu.Unlock()
	now := b.nowFn()
	b.pruneLocked(now)
	allowed := int(float64(len(b.requestTimes)) * b.maxRatio)
	if allowed < b.minRetries {
		allowed = b.minRetries
	}
	if len(b.retryTimes) >= allowed {
		return false
	}
	b.retryTimes = append(b.retryTimes, now)
	return true
}

// CallWithGuardrails executes fn with caller deadline propagation, capped retries,
// Full Jitter exponential backoff, and RetryBudget enforcement.
func CallWithGuardrails(
	ctx context.Context,
	budget *RetryBudget,
	maxAttempts int,
	baseBackoff time.Duration,
	rng *rand.Rand,
	fn func(context.Context) error,
) error {
	if maxAttempts < 1 {
		maxAttempts = 1
	}
	budget.RecordRequest()
	var lastErr error
	for attempt := 1; attempt <= maxAttempts; attempt++ {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		lastErr = fn(ctx)
		if lastErr == nil {
			return nil
		}
		if attempt == maxAttempts {
			return lastErr
		}
		if !budget.AllowRetry() {
			return fmt.Errorf("retry budget exhausted: %w", lastErr)
		}
		maxDelay := baseBackoff << (attempt - 1)
		delay := time.Duration(rng.Int63n(int64(maxDelay) + 1))
		timer := time.NewTimer(delay)
		select {
		case <-ctx.Done():
			timer.Stop()
			return ctx.Err()
		case <-timer.C:
		}
	}
	return lastErr
}

// NewGracefulServer builds an HTTP server with separate /healthz (local liveness)
// and /readyz (flipped to 503 immediately on shutdown so load balancers stop routing).
func NewGracefulServer(addr string, handler http.Handler) (*http.Server, *atomic.Bool) {
	ready := &atomic.Bool{}
	ready.Store(true)

	mux := http.NewServeMux()
	mux.HandleFunc("/healthz", func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte("ok\n"))
	})
	mux.HandleFunc("/readyz", func(w http.ResponseWriter, _ *http.Request) {
		if !ready.Load() {
			w.WriteHeader(http.StatusServiceUnavailable)
			_, _ = w.Write([]byte("draining\n"))
			return
		}
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte("ready\n"))
	})
	mux.Handle("/", handler)

	srv := &http.Server{
		Addr:              addr,
		Handler:           mux,
		ReadHeaderTimeout: 5 * time.Second,
		IdleTimeout:       60 * time.Second,
	}
	return srv, ready
}

// DrainServer flips readiness off, optionally waits preDrain, then drains active requests.
func DrainServer(srv *http.Server, ready *atomic.Bool, preDrain, drainTimeout time.Duration) error {
	ready.Store(false)
	if preDrain > 0 {
		time.Sleep(preDrain)
	}
	ctx, cancel := context.WithTimeout(context.Background(), drainTimeout)
	defer cancel()
	return srv.Shutdown(ctx)
}

func main() {
	app := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte("checkout-api ok\n"))
	})
	srv, ready := NewGracefulServer(":8080", app)

	go func() {
		if err := srv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
			fmt.Fprintf(os.Stderr, "server error: %v\n", err)
			os.Exit(1)
		}
	}()

	sigCh := make(chan os.Signal, 1)
	signal.Notify(sigCh, syscall.SIGTERM, syscall.SIGINT)
	<-sigCh

	if err := DrainServer(srv, ready, 2*time.Second, 25*time.Second); err != nil {
		fmt.Fprintf(os.Stderr, "graceful drain error: %v\n", err)
		os.Exit(1)
	}
}
