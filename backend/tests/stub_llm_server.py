"""A STUB, not a language model: an OpenAI-compatible endpoint that quotes the first binding chunk.

For checking the wiring (HTTP, MCP, frontend) without an API key. Never use it for the demo or
for official test results. Set LLM_BASE_URL=http://127.0.0.1:9100/v1 and LLM_MODEL=stub, then:

    python -m backend.tests.stub_llm_server
"""
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from backend.tests.fakes import extractive_answer


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        content = extractive_answer(request["messages"])
        body = json.dumps({"model": "stub", "choices": [{"message": {"content": content}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9100
    print(f"STUB LLM (not a real model): http://127.0.0.1:{port}/v1")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
