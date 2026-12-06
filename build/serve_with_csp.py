"""本地按指定 CSP 头伺服某个目录，用于验证内联哈希是否与产物一致。

用法：
  python serve_with_csp.py <目录> <端口> [CSP 来源文件]
CSP 来源文件若省略，则读取目录下的 package.json。
"""
import json
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DIST = Path(sys.argv[1]).resolve()
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8789

if len(sys.argv) > 3:
    source = Path(sys.argv[3])
    FIXED = True
    if source.suffix == ".json":
        CSP = json.loads(source.read_text(encoding="utf-8"))["csp"]
    else:
        CSP = source.read_text(encoding="utf-8").strip()
else:
    FIXED = False
    CSP = json.loads((DIST / "package.json").read_text(encoding="utf-8"))["csp"]


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DIST), **kwargs)

    def end_headers(self):
        # 每次请求都重读清单：重建之后 CSP 不会变成旧哈希
        policy = CSP
        if not FIXED:
            try:
                policy = json.loads((DIST / "package.json").read_text(encoding="utf-8"))["csp"]
            except Exception:
                policy = CSP
        self.send_header("Content-Security-Policy", policy)
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):
        pass


print("serving", DIST, "on", PORT, flush=True)
ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
