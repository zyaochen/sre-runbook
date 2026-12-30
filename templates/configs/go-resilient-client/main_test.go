package main

import (
	"context"
	"errors"
	"io"
	"math/rand"
	"net"
	"net/http"
	"strings"
	"testing"
	"time"
)

func TestRetryBudgetPreventsStorm(t *testing.T) {
	budget := NewRetryBudget(10*time.Second, 0.10, 2)
	rng := rand.New(rand.NewSource(42))
	errBackend := errors.New("upstream 503")

	totalCalls := 0
	for i := 0; i < 100; i++ {
		_ = CallWithGuardrails(
			context.Background(),
			budget,
			3,
			time.Millisecond,
			rng,
			func(context.Context) error {
				totalCalls++
				return errBackend
			},
		)
	}

	// Without a retry budget, 100 failed requests x 3 attempts = 300 calls (3x amplification).
	// With a 10% retry budget, retries are capped to <= 10 (total calls <= 112).
	if totalCalls > 115 {
		t.Fatalf("retry budget failed to bound amplification: got %d calls for 100 requests", totalCalls)
	}
	if totalCalls <= 100 {
		t.Fatalf("expected at least some retries within budget, got %d calls", totalCalls)
	}
}

func TestCallRespectsDeadline(t *testing.T) {
	budget := NewRetryBudget(10*time.Second, 0.50, 5)
	rng := rand.New(rand.NewSource(7))
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Millisecond)
	defer cancel()

	err := CallWithGuardrails(
		ctx,
		budget,
		5,
		100*time.Millisecond,
		rng,
		func(context.Context) error { return errors.New("transient") },
	)
	if !errors.Is(err, context.DeadlineExceeded) {
		t.Fatalf("expected context.DeadlineExceeded, got %v", err)
	}
}

func TestGracefulDrainCompletesInFlightAndFlipsReadiness(t *testing.T) {
	started := make(chan struct{})
	release := make(chan struct{})
	app := http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		close(started)
		<-release
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte("completed"))
	})

	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatalf("listen: %v", err)
	}
	srv, ready := NewGracefulServer(ln.Addr().String(), app)
	go func() { _ = srv.Serve(ln) }()

	// Launch an in-flight request before triggering shutdown.
	respCh := make(chan string, 1)
	errCh := make(chan error, 1)
	go func() {
		resp, err := http.Get("http://" + ln.Addr().String() + "/work")
		if err != nil {
			errCh <- err
			return
		}
		defer resp.Body.Close()
		body, _ := io.ReadAll(resp.Body)
		respCh <- string(body)
	}()

	<-started

	// Begin graceful drain with a short preDrain window so /readyz can be observed as 503.
	drainDone := make(chan error, 1)
	go func() {
		drainDone <- DrainServer(srv, ready, 60*time.Millisecond, 2*time.Second)
	}()

	time.Sleep(15 * time.Millisecond)
	rResp, err := http.Get("http://" + ln.Addr().String() + "/readyz")
	if err != nil {
		t.Fatalf("readyz check during preDrain: %v", err)
	}
	rResp.Body.Close()
	if rResp.StatusCode != http.StatusServiceUnavailable {
		t.Fatalf("expected /readyz 503 during drain, got %d", rResp.StatusCode)
	}

	close(release)

	select {
	case err := <-errCh:
		t.Fatalf("in-flight request failed during drain: %v", err)
	case body := <-respCh:
		if !strings.Contains(body, "completed") {
			t.Fatalf("unexpected body: %q", body)
		}
	case <-time.After(2 * time.Second):
		t.Fatal("timed out waiting for in-flight request")
	}

	if err := <-drainDone; err != nil {
		t.Fatalf("DrainServer returned error: %v", err)
	}
}
