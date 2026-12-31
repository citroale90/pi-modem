package main

import (
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"testing"
	"time"
)

func TestMatrix(t *testing.T) {
	for _, r := range []string{"autoheal", "self-healing", "modem-ui", "beszel-agent"} {
		g := Guard{role: r, ids: map[string]time.Time{}}
		for _, op := range []string{"/containers/create", "/images/create", "/containers/test/kill", "/containers/test/restart", "/containers/test/exec", "/exec/0123456789abcdef/start", "/containers/test/archive"} {
			if g.allow(httptest.NewRequest("POST", op, strings.NewReader("{}")), op) {
				t.Fatal(r, op)
			}
		}
		for _, p := range []string{"/containers/json", "/version", "/_ping"} {
			if !g.allow(httptest.NewRequest("GET", p, nil), p) {
				t.Fatal(r, p)
			}
		}
	}
}
func TestTight(t *testing.T) {
	g := Guard{role: "modem-ui", ids: map[string]time.Time{}, p: Policy{Commands: map[string][][]string{"a": {{"ok"}}}}}
	req := httptest.NewRequest("POST", "/containers/a/exec", strings.NewReader(`{"Cmd":["ok"],"Privileged":true,"Env":["fake"]}`))
	if !g.allow(req, req.URL.Path) {
		t.Fatal()
	}
	b, _ := io.ReadAll(req.Body)
	if strings.Contains(string(b), "Privileged") || strings.Contains(string(b), "fake") {
		t.Fatal()
	}
	g.grant("exec/0123456789abcdef")
	p := "/exec/0123456789abcdef/start"
	if !g.allow(httptest.NewRequest("POST", p, nil), p) {
		t.Fatal()
	}
	g.ids["exec/0123456789abcdef"] = time.Now().Add(-1 * time.Second)
	if g.allow(httptest.NewRequest("POST", p, nil), p) {
		t.Fatal()
	}
}
func TestImageMetadata(t *testing.T) {
	for _, role := range []string{"beszel-agent", "modem-ui", "autoheal", "self-healing"} {
		g := Guard{role: role}
		p := "/images/local/stack/example:current/json"
		if g.allow(httptest.NewRequest("GET", p, nil), p) != (role == "beszel-agent") {
			t.Fatal()
		}
		for _, q := range []string{"/images/local/get", "/images/load", "/images/create"} {
			if g.allow(httptest.NewRequest("GET", q, nil), q) {
				t.Fatal()
			}
		}
		if role == "beszel-agent" {
			req := httptest.NewRequest("GET", p, nil)
			rr := httptest.NewRecorder()
			rr.WriteString(`{"Id":"id","Config":{"Env":["sensitive"],"Labels":{"version":"ok","unlisted":"sensitive"}}}`)
			rsp := rr.Result()
			rsp.Request = req
			if g.filter(rsp) != nil {
				t.Fatal()
			}
			b, _ := io.ReadAll(rsp.Body)
			if strings.Contains(string(b), "sensitive") || !strings.Contains(string(b), "ok") {
				t.Fatal()
			}
		}
	}
}

func TestAutoheal(t *testing.T) {
	id := strings.Repeat("a", 64)
	g := Guard{role: "autoheal", ids: map[string]time.Time{}, p: Policy{Auto: []string{"custom-watch"}}}
	p := "/containers/" + id + "/restart"
	for _, tc := range []struct {
		name, health, label string
		ok                  bool
	}{
		{"other", "unhealthy", "true", false}, {"custom-watch", "healthy", "true", false},
		{"custom-watch", "unhealthy", "false", false}, {"custom-watch", "unhealthy", "true", true},
	} {
		r := httptest.NewRecorder()
		r.WriteString(`[{"Id":"` + id + `","Health":"` + tc.health + `","Names":["/` + tc.name + `"],"Labels":{"pdm.autoheal":"` + tc.label + `"}}]`)
		rsp := r.Result()
		rsp.Request = httptest.NewRequest("GET", "/v1.45/containers/json", nil)
		if e := g.filter(rsp); e != nil {
			t.Fatal(e)
		}
		if g.allow(httptest.NewRequest("POST", p, nil), p) != tc.ok {
			t.Fatal(tc)
		}
		if g.allow(httptest.NewRequest("POST", p, nil), p) {
			t.Fatal("replayed restart")
		}
	}
}

func TestPinnedProgram(t *testing.T) {
	g := Guard{role: "self-healing", p: Policy{Modem: "custom", Device: "cdc-wdm1", Band: "known program"}}
	cmd := []string{"/usr/bin/timeout", "-k", "1", "36", "/usr/local/bin/python3", "-I", "-S", "-", "read", "cdc-wdm1"}
	if result, ok := g.command("custom", cmd); !ok || result[7] != "-c" || result[8] != "known program" {
		t.Fatal(result)
	}
	if _, ok := g.command("other", cmd); ok {
		t.Fatal("wrong role")
	}
	cmd[8] = "prefer"
	if _, ok := g.command("custom", cmd); ok {
		t.Fatal("read-only")
	}
	cmd[8] = "read"
	cmd[9] = "cdc-wdm2"
	if _, ok := g.command("custom", cmd); ok {
		t.Fatal("wrong device")
	}
}

func TestInspection(t *testing.T) {
	g := Guard{role: "modem-ui"}
	r := httptest.NewRecorder()
	r.WriteString(`{"Config":{"Env":["private"],"Cmd":["private"],"Healthcheck":{"Test":["private"]}},"HostConfig":{"Binds":["private"]},"State":{"Health":{"Log":["private"],"Status":"healthy"}}}`)
	rsp := r.Result()
	rsp.Request = httptest.NewRequest("GET", "/containers/custom/json", nil)
	if e := g.filter(rsp); e != nil {
		t.Fatal(e)
	}
	b, _ := io.ReadAll(rsp.Body)
	if strings.Contains(string(b), "private") || !strings.Contains(string(b), "healthy") {
		t.Fatal("unexpected inspection fields")
	}
}

func TestLocalEngine(t *testing.T) {
	dir, e := os.MkdirTemp("", "guard-")
	if e != nil {
		t.Fatal(e)
	}
	defer os.RemoveAll(dir)
	engine = dir + "/e.sock"
	listener, e := net.Listen("unix", engine)
	if e != nil {
		t.Fatal(e)
	}
	server := &http.Server{Handler: http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/v1.45/containers/json" || r.Header.Get("Authorization") != "" {
			w.WriteHeader(400)
			return
		}
		io.WriteString(w, `[{"Names":["/visible"],"Command":"private"},{"Names":["/other"]}]`)
	})}
	go server.Serve(listener)
	defer server.Close()
	g := Guard{role: "modem-ui", p: Policy{Read: []string{"visible"}}}
	h := g.handler()
	req := httptest.NewRequest("GET", "/v1.45/containers/json?all=1", nil)
	req.Header.Set("Authorization", "private")
	rsp := httptest.NewRecorder()
	h.ServeHTTP(rsp, req)
	if rsp.Code != 200 || rsp.Body.String() != `[{"Names":["/visible"]}]` {
		t.Fatal("unexpected response", rsp.Code)
	}
	denied := httptest.NewRecorder()
	h.ServeHTTP(denied, httptest.NewRequest("POST", "/containers/visible/restart", nil))
	if denied.Code != 403 {
		t.Fatal("read-only role")
	}
}

func TestEngineSummary(t *testing.T) {
	for _, role := range []string{"modem-ui", "self-healing", "beszel-agent", "autoheal"} {
		g := Guard{role: role}
		req := httptest.NewRequest("GET", "/info", nil)
		if g.allow(req, "/info") != (role != "autoheal") {
			t.Fatal("engine summary policy", role)
		}
		if role == "autoheal" {
			continue
		}
		r := httptest.NewRecorder()
		r.WriteString(`{"ContainersRunning":2,"NCPU":4,"RegistryConfig":{"IndexConfigs":"omitted"},"HttpProxy":"omitted","DockerRootDir":"omitted"}`)
		rsp := r.Result()
		rsp.Request = req
		if e := g.filter(rsp); e != nil {
			t.Fatal(e)
		}
		b, _ := io.ReadAll(rsp.Body)
		if string(b) != `{"ContainersRunning":2,"NCPU":4}` {
			t.Fatal("unexpected engine summary")
		}
	}
}

func TestReadCategory(t *testing.T) {
	for path, want := range map[string]string{
		"/containers/json": "list", "/info": "engine", "/containers/private-name/stats": "stats",
		"/containers/private-name/json": "inspect", "/events": "", "/containers/example/logs": "",
	} {
		if readCategory("GET", path) != want || readCategory("POST", path) != "" {
			t.Fatal("unexpected timing category")
		}
	}
}
