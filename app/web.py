"""Flask app serving the local UI and JSON API."""

from __future__ import annotations

from flask import Flask, jsonify, request, send_from_directory

from . import config, costco, recipes, safeway, service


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

    @app.get("/api/retailers")
    def retailers():
        return jsonify(
            {"retailers": service.list_retailers(), "default": "safeway"}
        )

    @app.get("/api/store")
    def store():
        retailer = request.args.get("retailer")
        try:
            retailer_key, provider = service.resolve_retailer(retailer)
            return jsonify(
                {"store": provider.resolve_store(), "retailer": retailer_key}
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except (safeway.SafewayError, costco.CostcoError) as exc:
            return jsonify({"error": str(exc)}), 502

    @app.post("/api/lookup")
    def lookup():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            payload = {}
        text = (payload.get("text") or "").strip()
        retailer = payload.get("retailer")
        if not text:
            return jsonify({"error": "Paste at least one ingredient."}), 400
        if len(text) > 50_000:
            return jsonify({"error": "That list is too large."}), 400

        try:
            return jsonify(service.lookup_text(text, retailer))
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except (safeway.SafewayError, costco.CostcoError) as exc:
            return jsonify({"error": str(exc)}), 502
        except Exception:  # pragma: no cover - defensive
            app.logger.exception("Lookup failed")
            return jsonify({"error": "Unexpected server error while sorting."}), 500

    @app.post("/api/compare")
    def compare():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            payload = {}
        text = (payload.get("text") or "").strip()
        retailers = payload.get("retailers")
        if not text:
            return jsonify({"error": "Paste at least one ingredient."}), 400
        if len(text) > 50_000:
            return jsonify({"error": "That list is too large."}), 400
        if retailers is not None and not isinstance(retailers, list):
            return jsonify({"error": "retailers must be a list."}), 400

        try:
            return jsonify(service.compare_stores(text, retailers))
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except (safeway.SafewayError, costco.CostcoError) as exc:
            return jsonify({"error": str(exc)}), 502
        except Exception:  # pragma: no cover - defensive
            app.logger.exception("Store comparison failed")
            return jsonify({"error": "Unexpected server error while comparing."}), 500

    @app.post("/api/refresh")
    def refresh():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            payload = {}
        retailer = payload.get("retailer")
        ttl_days = payload.get("ttl_days")
        if ttl_days is not None:
            try:
                ttl_days = int(ttl_days)
            except (TypeError, ValueError):
                return jsonify({"error": "ttl_days must be an integer."}), 400
            if not 1 <= ttl_days <= 3650:
                return jsonify({"error": "ttl_days must be between 1 and 3650."}), 400

        try:
            return jsonify(service.refresh_stale(ttl_days, retailer))
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except (safeway.SafewayError, costco.CostcoError) as exc:
            return jsonify({"error": str(exc)}), 502
        except Exception:  # pragma: no cover - defensive
            app.logger.exception("Cache refresh failed")
            return jsonify({"error": "Unexpected server error while refreshing."}), 500

    @app.get("/api/cache/stats")
    def cache_stats():
        retailer = request.args.get("retailer")
        try:
            return jsonify(service.cache_stats(retailer))
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except (safeway.SafewayError, costco.CostcoError) as exc:
            return jsonify({"error": str(exc)}), 502
        except Exception:  # pragma: no cover - defensive
            app.logger.exception("Could not read cache stats")
            return jsonify({"error": "Unexpected server error while reading cache stats."}), 500

    @app.get("/api/recipes")
    def list_recipes():
        try:
            return jsonify({"recipes": recipes.list_recipes()})
        except Exception:  # pragma: no cover - defensive
            app.logger.exception("Could not read recipes")
            return jsonify({"error": "Unexpected server error while reading recipes."}), 500

    @app.post("/api/recipes")
    def create_recipe():
        payload = request.get_json(silent=True)
        try:
            recipe = recipes.create_recipe(payload)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except Exception:  # pragma: no cover - defensive
            app.logger.exception("Could not save recipe")
            return jsonify({"error": "Unexpected server error while saving recipe."}), 500
        return jsonify({"recipe": recipe}), 201

    @app.put("/api/recipes/<recipe_id>")
    def update_recipe(recipe_id: str):
        payload = request.get_json(silent=True)
        try:
            recipe = recipes.update_recipe(recipe_id, payload)
        except recipes.RecipeNotFound:
            return jsonify({"error": "Recipe not found."}), 404
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except Exception:  # pragma: no cover - defensive
            app.logger.exception("Could not update recipe")
            return jsonify({"error": "Unexpected server error while updating recipe."}), 500
        return jsonify({"recipe": recipe})

    @app.delete("/api/recipes/<recipe_id>")
    def delete_recipe(recipe_id: str):
        try:
            recipes.delete_recipe(recipe_id)
        except recipes.RecipeNotFound:
            return jsonify({"error": "Recipe not found."}), 404
        except Exception:  # pragma: no cover - defensive
            app.logger.exception("Could not delete recipe")
            return jsonify({"error": "Unexpected server error while deleting recipe."}), 500
        return jsonify({"deleted": True, "recipe_id": recipe_id})

    @app.get("/api/health")
    def health():
        return jsonify({"ok": True})

    return app
