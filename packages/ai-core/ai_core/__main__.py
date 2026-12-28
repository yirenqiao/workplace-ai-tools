"""python -m ai_core serve [--port 8799] | detect"""
from __future__ import annotations

import argparse
import json


def main() -> None:
    parser = argparse.ArgumentParser(prog="ai_core")
    sub = parser.add_subparsers(dest="cmd", required=True)
    serve = sub.add_parser("serve", help="OpenAI-compatible local service for other apps")
    serve.add_argument("--port", type=int, default=8799)
    sub.add_parser("detect", help="show this computer and the recommended model")
    args = parser.parse_args()
    if args.cmd == "serve":
        import uvicorn
        from .server import create_app
        uvicorn.run(create_app(), host="127.0.0.1", port=args.port, log_level="warning")
    else:
        from .core import Core
        core = Core()
        print(json.dumps({"hardware": core.hardware(), "recommend": {k: v for k, v in core.recommend().items() if k != "all"}},
                         ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
