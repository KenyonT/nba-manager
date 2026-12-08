"""Servidor web local do NBA Manager (Flask). Serve a página e repassa /api/* para a GameAPI."""
from __future__ import annotations

import argparse
import threading
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

from ..league import League
from .api import GameAPI

STATIC = Path(__file__).parent / "static"


def create_app(save_path: Path = Path("save.pkl")) -> Flask:
    app = Flask(__name__, static_folder=None)
    league = League.load(save_path) if save_path.exists() else None
    game = GameAPI(league, on_save=lambda lg: lg.save(save_path))
    lock = threading.Lock()

    @app.route("/api/<path:_>", methods=["GET", "POST"])
    def api(_):
        body = request.get_json(silent=True) if request.method == "POST" else None
        url = request.full_path if request.query_string else request.path
        with lock:
            status, data = game.handle(request.method, url, body)
        return jsonify(data), status

    @app.get("/")
    def index():
        return send_from_directory(STATIC, "index.html")

    @app.get("/<path:filename>")
    def static_files(filename: str):
        return send_from_directory(STATIC, filename)

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="NBA Manager — site local")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--save", type=Path, default=Path("save.pkl"))
    args = parser.parse_args()
    app = create_app(args.save)
    print(f"🏀 NBA Manager rodando em http://{args.host}:{args.port}")
    app.run(host=args.host, port=args.port, debug=False)


if __name__ == "__main__":
    main()
