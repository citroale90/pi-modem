// Local, per-client permissions for the Podman Docker API.
package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"net/http/httputil"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"sync"
	"time"
)

type Policy struct {
	Read, Action, Restart, Auto []string
	Modem, Termix, Device       string
	Commands                    map[string][][]string
	Band                        string
	AllowChanges                bool
}
type Guard struct {
	role string
	p    Policy
	mu   sync.Mutex
	ids  map[string]time.Time
}

var engine string
var version = regexp.MustCompile("^/v[0-9]+[.][0-9]+/")
var imageInfo = regexp.MustCompile("^/images/([A-Za-z0-9:_.@-]+/)*[A-Za-z0-9:_.@-]+/json$")
var endpoint = regexp.MustCompile("^/containers/([a-zA-Z0-9_.-]+)/([a-z]+)$")
var execPath = regexp.MustCompile("^/exec/([a-f0-9]{12,64})/(start|json)$")
var dev = regexp.MustCompile("^(/dev/)?cdc-wdm[0-9]+$")

func (g *Guard) grant(k string) {
	g.mu.Lock()
	defer g.mu.Unlock()
	for key, t := range g.ids {
		if time.Now().After(t) {
			delete(g.ids, key)
		}
	}
	if len(g.ids) < 256 {
		g.ids[k] = time.Now().Add(2 * time.Minute)
	}
}
func (g *Guard) has(k string) bool {
	g.mu.Lock()
	defer g.mu.Unlock()
	return g.ids[k].After(time.Now())
}
func (g *Guard) consume(key string) bool {
	g.mu.Lock()
	defer g.mu.Unlock()
	ok := g.ids[key].After(time.Now())
	delete(g.ids, key)
	return ok
}
func body(r *http.Request, v any) bool {
	b, err := io.ReadAll(io.LimitReader(r.Body, 32769))
	return err == nil && len(b) <= 32768 && json.Unmarshal(b, v) == nil
}
func setBody(r *http.Request, v any) {
	b, _ := json.Marshal(v)
	r.Body = io.NopCloser(bytes.NewReader(b))
	r.ContentLength = int64(len(b))
	r.TransferEncoding = nil
	r.Header.Set("Content-Type", "application/json")
}

var move = regexp.MustCompile("^move-(auto|b3|b7|multi)-(auto|b3|b7|multi)$")

func (g *Guard) bandAllowed(op string) bool {
	return slices.Contains([]string{"probe", "read", "read-hierarchy"}, op) ||
		g.p.AllowChanges && (op == "prefer" || op == "restore" || move.MatchString(op))
}

func (g *Guard) command(name string, cmd []string) ([]string, bool) {
	for _, c := range g.p.Commands[name] {
		if slices.Equal(c, cmd) {
			return cmd, true
		}
	}
	if g.role == "self-healing" && name == g.p.Modem && g.p.Device != "" {
		if len(cmd) == 9 && slices.Equal(cmd[:7], []string{"/usr/bin/timeout", "-k", "1", "7", "/usr/bin/qmicli", "-p", "-d"}) && dev.MatchString(cmd[7]) && cmd[7] == "/dev/"+g.p.Device && (cmd[8] == "--nas-get-cell-location-info" || cmd[8] == "--nas-get-signal-info") {
			return cmd, true
		}
		if len(cmd) == 10 && slices.Equal(cmd[:8], []string{"/usr/bin/timeout", "-k", "1", "36", "/usr/local/bin/python3", "-I", "-S", "-"}) && g.bandAllowed(cmd[8]) && cmd[9] == g.p.Device && dev.MatchString(cmd[9]) && g.p.Band != "" {
			// Only the installed program is allowed to run. Ignore code supplied on stdin.
			return append(append(cmd[:7:7], "-c", g.p.Band), cmd[8:]...), true
		}
	}
	return nil, false
}
func (g *Guard) allow(r *http.Request, path string) bool {
	get := r.Method == "GET" || r.Method == "HEAD"
	if get && (path == "/_ping" || path == "/version" || path == "/info" && g.role != "autoheal") {
		return true
	}
	if get && g.role == "beszel-agent" && imageInfo.MatchString(path) {
		r.URL.RawQuery = ""
		r.URL.RawPath = ""
		return true
	}
	if get && path == "/containers/json" {
		if g.role == "autoheal" {
			q := url.Values{}
			q.Set("filters", `{"health":["unhealthy"],"label":["pdm.autoheal=true"]}`)
			r.URL.RawQuery = q.Encode()
		}
		return true
	}
	if m := execPath.FindStringSubmatch(path); m != nil {
		if !g.has("exec/" + m[1]) {
			return false
		}
		if get {
			return m[2] == "json"
		}
		if r.Method != "POST" || m[2] != "start" {
			return false
		}
		r.URL.RawQuery = ""
		setBody(r, map[string]bool{"Detach": false, "Tty": false})
		return true
	}
	m := endpoint.FindStringSubmatch(path)
	if m == nil {
		return false
	}
	n, op := m[1], m[2]
	if get {
		if g.role == "beszel-agent" {
			return slices.Contains([]string{"stats", "json", "logs", "top"}, op)
		}
		if !slices.Contains(g.p.Read, n) {
			return false
		}
		return op == "json" || (g.role == "modem-ui" && (op == "logs" || op == "stats")) || (g.role == "self-healing" && op == "top" && n == g.p.Termix)
	}
	if r.Method != "POST" {
		return false
	}
	if op == "exec" {
		r.URL.RawQuery = ""
		var req struct{ Cmd []string }
		if !body(r, &req) {
			return false
		}
		cmd, ok := g.command(n, req.Cmd)
		if !ok {
			return false
		}
		setBody(r, map[string]any{"AttachStdout": true, "AttachStderr": true, "Tty": false, "Cmd": cmd})
		return true
	}
	if op == "restart" && (slices.Contains(g.p.Restart, n) || g.role == "autoheal" && g.consume("unhealthy/"+n)) {
		return true
	}
	return (op == "start" || op == "stop") && slices.Contains(g.p.Action, n)
}
func (g *Guard) filter(r *http.Response) error {
	p := version.ReplaceAllString(r.Request.URL.Path, "/")
	if r.StatusCode >= 300 || r.Request.Method == "HEAD" {
		return nil
	}
	list := p == "/containers/json"
	exec := strings.HasSuffix(p, "/exec")
	inspect := endpoint.MatchString(p) && strings.HasSuffix(p, "/json")
	image := g.role == "beszel-agent" && imageInfo.MatchString(p)
	if !(list || exec || inspect || image || p == "/info") {
		return nil
	}
	b, e := io.ReadAll(io.LimitReader(r.Body, 8<<20))
	r.Body.Close()
	if e != nil {
		return e
	}
	var out any
	if list {
		var rows []map[string]any
		if e = json.Unmarshal(b, &rows); e != nil {
			return e
		}
		clean := make([]map[string]any, 0, len(rows))
		for _, row := range rows {
			names, _ := row["Names"].([]any)
			if len(names) == 0 {
				continue
			}
			n := strings.TrimPrefix(fmt.Sprint(names[0]), "/")
			if g.role == "autoheal" {
				labels, _ := row["Labels"].(map[string]any)
				health, _ := row["Health"].(string)
				if status, ok := row["Health"].(map[string]any); ok {
					health, _ = status["Status"].(string)
				}
				if !slices.Contains(g.p.Auto, n) || labels["pdm.autoheal"] != "true" || !(health == "unhealthy" || health == "" && strings.Contains(fmt.Sprint(row["Status"]), "(unhealthy)")) {
					continue
				}
				id, _ := row["Id"].(string)
				if len(id) != 64 {
					continue
				}
				g.grant("unhealthy/" + id)
			} else if g.role != "beszel-agent" && !slices.Contains(g.p.Read, n) {
				continue
			}
			delete(row, "Command")
			delete(row, "Mounts")
			if g.role == "autoheal" {
				row = map[string]any{"Id": row["Id"], "Names": names, "Labels": map[string]string{"pdm.autoheal": "true"}, "Status": row["Status"]}
			}
			clean = append(clean, row)
		}
		out = clean
	} else {
		var row map[string]any
		if e = json.Unmarshal(b, &row); e != nil {
			return e
		}
		if p == "/info" {
			// Fields read by docker_summary. Omit proxy URLs, registry data and local paths.
			safe := map[string]any{}
			for _, k := range []string{"Containers", "ContainersRunning", "ContainersPaused", "ContainersStopped", "Images", "NCPU", "MemTotal", "Name"} {
				if v, ok := row[k]; ok {
					safe[k] = v
				}
			}
			row = safe
		} else if image {
			safe := map[string]any{}
			for _, k := range []string{"Id", "ID", "RepoTags", "RepoDigests", "Created", "Size", "Os", "Architecture"} {
				if v, ok := row[k]; ok {
					safe[k] = v
				}
			}
			labels := map[string]any{}
			if c, ok := row["Config"].(map[string]any); ok {
				if ls, ok := c["Labels"].(map[string]any); ok {
					for _, k := range []string{"org.opencontainers.image.version", "org.opencontainers.image.revision", "org.opencontainers.image.created", "version"} {
						if v, ok := ls[k]; ok {
							labels[k] = v
						}
					}
				}
			}
			safe["Config"] = map[string]any{"Labels": labels}
			row = safe
		} else if exec {
			g.grant("exec/" + fmt.Sprint(row["Id"]))
		} else {
			for _, k := range []string{"Args", "Path", "GraphDriver"} {
				delete(row, k)
			}
			if g.role != "modem-ui" {
				delete(row, "Mounts")
			}
			if st, ok := row["State"].(map[string]any); ok {
				if h, ok := st["Health"].(map[string]any); ok {
					delete(h, "Log")
				}
			}
			if h, ok := row["HostConfig"].(map[string]any); ok {
				row["HostConfig"] = map[string]any{"NetworkMode": h["NetworkMode"], "RestartPolicy": h["RestartPolicy"], "Privileged": h["Privileged"]}
			}
			if c, ok := row["Config"].(map[string]any); ok {
				if h, ok := c["Healthcheck"].(map[string]any); ok && h["Test"] != nil {
					h["Test"] = []string{"CHECK"}
				}
				delete(c, "Cmd")
				delete(c, "Entrypoint")
			}
			if cfg, ok := row["Config"].(map[string]any); ok {
				for _, k := range []string{"Env", "CreateCommand"} {
					delete(cfg, k)
				}
			}
		}
		out = row
	}
	b, e = json.Marshal(out)
	if e != nil {
		return e
	}
	r.Body = io.NopCloser(bytes.NewReader(b))
	r.ContentLength = int64(len(b))
	r.Header.Set("Content-Length", strconv.Itoa(len(b)))
	return nil
}

// Never log the actual path, query, payload, container ID or upstream error.
func readCategory(method, path string) string {
	if method != "GET" {
		return ""
	}
	switch path {
	case "/containers/json":
		return "list"
	case "/info", "/version", "/_ping":
		return "engine"
	}
	if strings.HasPrefix(path, "/containers/") {
		switch {
		case strings.HasSuffix(path, "/json"):
			return "inspect"
		case strings.HasSuffix(path, "/stats"):
			return "stats"
		}
	}
	return ""
}

func (g *Guard) handler() http.Handler {
	proxy := &httputil.ReverseProxy{Transport: &http.Transport{DisableCompression: true, ResponseHeaderTimeout: 55 * time.Second, DialContext: func(c context.Context, _, _ string) (net.Conn, error) {
		return (&net.Dialer{Timeout: 4 * time.Second}).DialContext(c, "unix", engine)
	}},
		Rewrite: func(p *httputil.ProxyRequest) {
			p.Out.URL.Scheme = "http"
			p.Out.URL.Host = "localhost"
			p.Out.Host = "localhost"
			p.Out.Header = http.Header{"Content-Type": {"application/json"}, "User-Agent": {"pdm-guard"}}
			if strings.EqualFold(p.In.Header.Get("Upgrade"), "tcp") && strings.HasPrefix(version.ReplaceAllString(p.In.URL.Path, "/"), "/exec/") {
				p.Out.Header.Set("Connection", "Upgrade")
				p.Out.Header.Set("Upgrade", "tcp")
			}
		}, ModifyResponse: g.filter, ErrorLog: log.New(io.Discard, "", 0)}
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		p := version.ReplaceAllString(r.URL.Path, "/")
		if (r.URL.RawPath != "" && !(g.role == "beszel-agent" && imageInfo.MatchString(p))) || r.URL.IsAbs() || strings.Contains(p, "..") || !g.allow(r, p) {
			safe := ""
			for _, token := range strings.Split(strings.TrimPrefix(p, "/"), "/") {
				if slices.Contains(strings.Fields("containers exec json logs stats top images events system libpod info _ping version networks pods volumes start kill restart stop update inspect list processes changes disk df archive health healthcheck ping generate export exists"), token) {
					safe += "/" + token
				} else {
					safe += "/*"
				}
			}
			if len(safe) > 80 {
				safe = "other"
			}
			log.Print(g.role, " denied ", r.Method, " ", safe)
			http.Error(w, "denied", 403)
			return
		}
		if r.Method == "POST" && !strings.HasSuffix(p, "/exec") && !strings.HasPrefix(p, "/exec/") {
			r.Body = http.NoBody
			r.ContentLength = 0
			r.TransferEncoding = nil
			t, err := strconv.Atoi(r.URL.Query().Get("t"))
			r.URL.RawQuery = ""
			if err == nil && t >= 0 && t <= 60 {
				r.URL.RawQuery = "t=" + strconv.Itoa(t)
			}
		}
		if op := readCategory(r.Method, p); op != "" {
			start := time.Now()
			defer func() {
				if elapsed := time.Since(start); elapsed >= time.Second {
					log.Printf("%s slow engine read %s duration_ms=%d canceled=%t", g.role, op, elapsed.Milliseconds(), r.Context().Err() != nil)
				}
			}()
		}
		proxy.ServeHTTP(w, r)
	})
}
func main() {
	engine = os.Getenv("PDM_ENGINE_SOCKET")
	if !filepath.IsAbs(engine) {
		log.Fatal("PDM_ENGINE_SOCKET must be an absolute Unix socket path")
	}
	if info, err := os.Stat("."); err != nil || info.Mode().Perm() != 0700 {
		log.Fatal("private working directory required")
	}
	var policies map[string]Policy
	b, e := os.ReadFile("policy.json")
	if e != nil || json.Unmarshal(b, &policies) != nil || len(policies) == 0 {
		log.Fatal("bad policy")
	}
	for role, pol := range policies {
		if !slices.Contains([]string{"autoheal", "modem-ui", "self-healing", "beszel-agent"}, role) {
			log.Fatal("unknown role")
		}
		g := &Guard{role: role, p: pol, ids: map[string]time.Time{}}
		dir := filepath.Join(".", role)
		if err := os.MkdirAll(dir, 0700); err != nil {
			log.Fatal(err)
		}
		if info, err := os.Lstat(dir); err != nil || !info.IsDir() || (info.Mode().Perm() != 0700 && info.Mode().Perm() != 0710) {
			log.Fatal("private role directory required")
		}
		// Parent stays private. A rootful, cap-dropped client may need the operator group inside its role bind.
		if err := os.Chmod(dir, 0710); err != nil {
			log.Fatal(err)
		}
		path := filepath.Join(dir, "engine.sock")
		if info, err := os.Lstat(path); err == nil && info.Mode()&os.ModeSocket != 0 {
			os.Remove(path)
		}
		l, e := net.Listen("unix", path)
		if e != nil {
			log.Fatal(e)
		}
		if err := os.Chmod(path, 0660); err != nil {
			log.Fatal(err)
		}
		s := &http.Server{Handler: g.handler(), ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 20 * time.Second, IdleTimeout: 45 * time.Second, MaxHeaderBytes: 16384}
		go func() { log.Fatal(s.Serve(l)) }()
	}
	log.Print(len(policies), " local policies ready")
	select {}
}
