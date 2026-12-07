"""Flask app serving the local UI and JSON API."""

from __future__ import annotations

from flask import Flask, jsonify, request, send_from_directory

from . import config, safeway, service


def create_app() -> Flask:
    app = Flask(
        __name__,
        static_folder=str(config.WEB_DIR),
        static_url_path="/static",
    )
    app.config["JSON_SORT_KEYS"] = False
    app.json.sort_keys = False

    @app.after_request
    def no_api_cache(response):
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/")
    def index():
        return send_from_directory(config.WEB_DIR, "index.html")

    @app.get("/api/store")
    def store():
        try:
            return jsonify({"store": safeway.resolve_store()})
        except safeway.SafewayError as exc:
            return jsonify({"error": str(exc)}), 502

    @app.post("/api/lookup")
    def lookup():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            payload = {}
        text = (payload.get("text") or "").strip()
        if not text:
            return jsonify({"error": "Paste at least one ingredient."}), 400
        if len(text) > 50_000:
            return jsonify({"error": "That list is too large."}), 400

        try:
            return jsonify(service.lookup_text(text))
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except safeway.SafewayError as exc:
            return jsonify({"error": str(exc)}), 502
        except Exception:  # pragma: no cover - defensive
            app.logger.exception("Lookup failed")
            return jsonify({"error": "Unexpected server error while sorting."}), 500

    @app.post("/api/refresh")
    def refresh():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            payload = {}
        ttl_days = payload.get("ttl_days")
        if ttl_days is not None:
            try:
                ttl_days = int(ttl_days)
            except (TypeError, ValueError):
                return jsonify({"error": "ttl_days must be an integer."}), 400
            if not 1 <= ttl_days <= 3650:
                return jsonify({"error": "ttl_days must be between 1 and 3650."}), 400

        try:
            return jsonify(service.refresh_stale(ttl_days))
        except safeway.SafewayError as exc:
            return jsonify({"error": str(exc)}), 502
        except Exception:  # pragma: no cover - defensive
            app.logger.exception("Cache refresh failed")
            return jsonify({"error": "Unexpected server error while refreshing."}), 500

    @app.get("/api/cache/stats")
    def cache_stats():
        try:
            return jsonify(service.cache_stats())
        except safeway.SafewayError as exc:
            return jsonify({"error": str(exc)}), 502
        except Exception:  # pragma: no cover - defensive
            app.logger.exception("Could not read cache stats")
            return jsonify({"error": "Unexpected server error while reading cache stats."}), 500

    @app.get("/api/health")
    def health():
        return jsonify({"ok": True})

    return app
