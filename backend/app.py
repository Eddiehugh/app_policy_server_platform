from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
import cgi
import json
import threading
import uuid

from services.compliance_detector import detect_compliance
from services.generator import generate_clause
from services.pdf_report import build_compliance_pdf


BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"
UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
DETECT_JOBS = {}
DETECT_JOBS_LOCK = threading.Lock()


class AppHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(FRONTEND_DIR), **kwargs)

    def _send_json(self, payload: dict, status: int = 200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, body: bytes, content_type: str, filename: str, status: int = 200):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw) if raw else {}

    def do_OPTIONS(self):
        self._send_json({"status": "ok"})

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/health":
            self._send_json({"status": "ok"})
            return
        if parsed.path == "/api/compliance/detect-status":
            self.handle_detect_status(parsed)
            return
        if parsed.path.startswith("/api/"):
            self._send_json({"status": "error", "message": "not found"}, 404)
            return
        super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/upload-text":
            self.handle_upload_text()
            return
        if parsed.path == "/api/upload-file":
            self.handle_upload_file()
            return
        if parsed.path == "/api/compliance/detect":
            self.handle_detect()
            return
        if parsed.path == "/api/compliance/detect-async":
            self.handle_detect_async()
            return
        if parsed.path == "/api/report/pdf":
            self.handle_report_pdf()
            return
        if parsed.path == "/api/generation/generate":
            self.handle_generate()
            return
        self._send_json({"status": "error", "message": "not found"}, 404)

    def handle_upload_text(self):
        payload = self._read_json()
        text = (payload.get("text") or "").strip()
        if not text:
            self._send_json({"status": "error", "message": "text is required"}, 400)
            return
        doc_id = uuid.uuid4().hex
        filename = payload.get("filename") or f"{doc_id}.txt"
        save_path = UPLOAD_DIR / f"{doc_id}_{Path(filename).name}"
        save_path.write_text(text, encoding="utf-8")
        self._send_json({
            "status": "ok",
            "doc_id": doc_id,
            "filename": save_path.name,
            "length": len(text),
            "text_preview": text[:1200]
        })

    def handle_upload_file(self):
        ctype, _ = cgi.parse_header(self.headers.get("Content-Type", ""))
        if ctype != "multipart/form-data":
            self._send_json({"status": "error", "message": "multipart/form-data required"}, 400)
            return
        form = cgi.FieldStorage(
            fp=self.rfile,
            headers=self.headers,
            environ={"REQUEST_METHOD": "POST", "CONTENT_TYPE": self.headers.get("Content-Type", "")},
        )
        if "file" not in form:
            self._send_json({"status": "error", "message": "file is required"}, 400)
            return
        file_item = form["file"]
        filename = Path(file_item.filename or "upload.bin").name
        binary = file_item.file.read()
        doc_id = uuid.uuid4().hex
        save_path = UPLOAD_DIR / f"{doc_id}_{filename}"
        save_path.write_bytes(binary)
        preview = ""
        ext = save_path.suffix.lower()
        if ext in {".txt", ".md"}:
            try:
                preview = save_path.read_text(encoding="utf-8")[:1200]
            except UnicodeDecodeError:
                preview = ""
        self._send_json({
            "status": "ok",
            "doc_id": doc_id,
            "filename": save_path.name,
            "size": len(binary),
            "text_preview": preview,
        })

    def handle_detect(self):
        payload = self._read_json()
        try:
            result = detect_compliance(payload)
            self._send_json({"status": "ok", "result": result})
        except Exception as exc:
            self._send_json({"status": "error", "message": str(exc)}, 500)

    def handle_detect_async(self):
        payload = self._read_json()
        job_id = uuid.uuid4().hex
        with DETECT_JOBS_LOCK:
            DETECT_JOBS[job_id] = {
                "status": "running",
                "progress": 0,
                "stage": "任务已创建",
                "current": 0,
                "total": 0,
                "chunks": 0,
                "text_length": 0,
                "issue_counts": {"missing": 0, "hard": 0, "ambiguity": 0},
                "errors": [],
                "partial_result": None,
                "result": None,
                "message": "",
            }

        def update_job(update: dict):
            with DETECT_JOBS_LOCK:
                job = DETECT_JOBS.get(job_id)
                if not job:
                    return
                job.update(update)

        def worker():
            try:
                result = detect_compliance(payload, progress_callback=update_job)
                update_job({
                    "status": "done",
                    "progress": 100,
                    "stage": "检测完成",
                    "issue_counts": {
                        "missing": len((result.get("integrity") or {}).get("missing") or []),
                        "hard": len((result.get("readability") or {}).get("hard") or []),
                        "ambiguity": len((result.get("ambiguity") or {}).get("items") or []),
                    },
                    "errors": (result.get("meta") or {}).get("errors") or [],
                    "result": result,
                })
            except Exception as exc:
                update_job({
                    "status": "error",
                    "progress": 100,
                    "stage": "检测失败",
                    "message": str(exc),
                })

        threading.Thread(target=worker, daemon=True).start()
        self._send_json({"status": "ok", "job_id": job_id})

    def handle_detect_status(self, parsed):
        query = parse_qs(parsed.query)
        job_id = (query.get("job_id") or [""])[0]
        if not job_id:
            self._send_json({"status": "error", "message": "job_id is required"}, 400)
            return
        with DETECT_JOBS_LOCK:
            job = DETECT_JOBS.get(job_id)
            payload = dict(job) if job else None
        if not payload:
            self._send_json({"status": "error", "message": "job not found"}, 404)
            return
        self._send_json({"status": "ok", "job": payload})

    def handle_report_pdf(self):
        payload = self._read_json()
        try:
            body = build_compliance_pdf(payload)
            self._send_bytes(body, "application/pdf", "compliance-report.pdf")
        except Exception as exc:
            self._send_json({"status": "error", "message": str(exc)}, 500)

    def handle_generate(self):
        payload = self._read_json()
        try:
            draft = generate_clause(payload)
            self._send_json({"status": "ok", "draft": draft})
        except Exception as exc:
            self._send_json({"status": "error", "message": str(exc)}, 500)


def run(host: str = "0.0.0.0", port: int = 9000):
    server = ThreadingHTTPServer((host, port), AppHandler)
    print(f"server started at http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    run()
