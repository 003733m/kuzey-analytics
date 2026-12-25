"""Local-only, dependency-free chat UI for Kuzey Analytics."""
import argparse
import json
import os
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from src.conversation import ConversationSession
from src.engine import AnalyticsEngine
from src.providers.local import OllamaProvider

ASSETS = Path(__file__).resolve().parent / "web"
MAX_SESSIONS = 32
TTL_SECONDS = 1800
MAX_BODY = 20000


def make_handler(engine, provider, db_name, model, port):
    sessions = {}
    lock = threading.RLock()
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    asset_paths = {
        "/": ("index.html", "text/html; charset=utf-8"),
        "/style.css": ("style.css", "text/css; charset=utf-8"),
        "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            # Do not log questions, session tokens or SQL.
            pass

        def _trusted(self):
            host = self.headers.get("Host", "")
            origin = self.headers.get("Origin")
            return host in allowed_hosts and (origin is None or origin == "http://" + host)

        def _send(self, status, body, mime="application/json; charset=utf-8"):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status, data):
            self._send(status, json.dumps(data, ensure_ascii=False, allow_nan=False, default=str).encode())

        def do_GET(self):
            if not self._trusted():
                return self._json(403, {"error": "Yerel bağlantı gerekli."})
            asset = asset_paths.get(self.path)
            if not asset:
                return self._json(404, {"error": "Bulunamadı."})
            name, mime = asset
            self._send(200, (ASSETS / name).read_bytes(), mime)

        def do_POST(self):
            if not self._trusted():
                return self._json(403, {"error": "Yerel bağlantı gerekli."})
            try:
                if self.headers.get_content_type() != "application/json":
                    raise ValueError()
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= MAX_BODY:
                    raise ValueError()
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict):
                    raise ValueError()
            except (ValueError, UnicodeDecodeError):
                return self._json(400, {"error": "Geçersiz istek."})
            with lock:
                now = time.monotonic()
                for token, (last_seen, _) in list(sessions.items()):
                    if now - last_seen > TTL_SECONDS:
                        del sessions[token]
                if self.path == "/api/session":
                    if len(sessions) >= MAX_SESSIONS:
                        del sessions[min(sessions, key=lambda k: sessions[k][0])]
                    token = secrets.token_urlsafe(32)
                    sessions[token] = (now, ConversationSession(engine, provider))
                    return self._json(200, {"session_id": token, "database": db_name, "model": model})
                token = body.get("session_id")
                if not isinstance(token, str) or token not in sessions:
                    return self._json(410, {"error": "Oturum sona erdi. Yeni sohbet başlatın."})
                _, session = sessions[token]
                sessions[token] = (now, session)
                if self.path == "/api/reset":
                    session.reset()
                    return self._json(200, {"ok": True})
                if self.path != "/api/chat":
                    return self._json(404, {"error": "Bulunamadı."})
                question = body.get("question")
                if not isinstance(question, str) or not question.strip() or len(question) > 4000:
                    return self._json(400, {"error": "1–4000 karakterlik bir soru yazın."})
                try:
                    start = time.perf_counter()
                    result = session.ask(question)
                    elapsed = time.perf_counter() - start
                    payload = result.to_record(question, secrets.token_hex(5))
                    payload.update(action=result.action, route=result.route,
                                   columns=result.columns, latency=round(elapsed, 2),
                                   state=session.state.to_context())
                    sessions[token] = (time.monotonic(), session)
                    return self._json(200, payload)
                except Exception:
                    return self._json(500, {"error": "Sorgu tamamlanamadı. Ollama servisinin çalıştığını kontrol edin."})

    return Handler


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--model", default=os.environ.get("OLLAMA_MODEL", "qwen3:8b"))
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if not args.db.is_file():
        parser.error("Veritabanı bulunamadı.")
    if args.model.endswith((":cloud", "-cloud")):
        parser.error("Bu demo yerel model gerektirir; cloud model seçilemez.")
    # The demo is local-only, including its model transport.
    os.environ["OLLAMA_HOST"] = "http://127.0.0.1:11434"
    provider = OllamaProvider(model=args.model)
    engine = AnalyticsEngine(provider, args.db)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(
        engine, provider, args.db.name, args.model, args.port,
    ))
    print(f"Kuzey Analytics: http://127.0.0.1:{args.port}")
    print("Yerel demo — kapatmak için Ctrl+C")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
