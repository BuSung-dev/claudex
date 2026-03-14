from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from flask import Flask, Response, jsonify, request, stream_with_context

from .config import ProxyConfig, load_config
from .errors import ProxyError
from .service import ProxyService
from .sse import encode_sse

_LOGGER = logging.getLogger("codex_to_claude")


def _anthropic_models_response(config: ProxyConfig) -> dict[str, Any]:
    created_at = datetime.now(timezone.utc).isoformat()
    models = []
    for model_name in config.claude.model_map:
        models.append(
            {
                "type": "model",
                "id": model_name,
                "display_name": model_name,
                "created_at": created_at,
            }
        )
    return {"data": models, "has_more": False, "first_id": None, "last_id": None}


def create_app(config: ProxyConfig | None = None) -> Flask:
    resolved_config = config or load_config()
    service = ProxyService(resolved_config)
    app = Flask(__name__)
    app.config["CTC_CONFIG"] = resolved_config

    @app.before_request
    def log_request() -> None:
        _LOGGER.info("%s %s", request.method, request.full_path)

    @app.get("/healthz")
    def healthz() -> Response:
        return jsonify(
            {
                "ok": True,
                "base_url": resolved_config.codex.base_url,
                "auth_file": str(resolved_config.auth.resolved_auth_file),
            }
        )

    @app.get("/v1/models")
    def list_models() -> Response:
        return jsonify(_anthropic_models_response(resolved_config))

    @app.get("/v1/models/<model_id>")
    def get_model(model_id: str) -> Response:
        models = _anthropic_models_response(resolved_config)["data"]
        for model in models:
            if model["id"] == model_id:
                return jsonify(model)
        error = ProxyError(
            message=f"Unknown model: {model_id}",
            status_code=404,
            anthropic_type="not_found_error",
        )
        return jsonify(error.to_anthropic_error()), error.status_code

    @app.post("/v1/messages/count_tokens")
    def count_tokens() -> Response:
        try:
            payload = request.get_json(force=True)
        except Exception as exc:  # noqa: BLE001
            error = ProxyError(
                message=f"Invalid JSON request body: {exc}",
                status_code=400,
                anthropic_type="invalid_request_error",
            )
            return jsonify(error.to_anthropic_error()), error.status_code
        return jsonify(service.count_tokens(payload))

    @app.post("/v1/messages")
    def messages() -> Response:
        try:
            payload = request.get_json(force=True)
        except Exception as exc:  # noqa: BLE001
            error = ProxyError(
                message=f"Invalid JSON request body: {exc}",
                status_code=400,
                anthropic_type="invalid_request_error",
            )
            return jsonify(error.to_anthropic_error()), error.status_code

        try:
            if payload.get("stream", False):

                def generate() -> Any:
                    try:
                        yield from service.stream(payload)
                    except ProxyError as error:
                        yield encode_sse("error", error.to_anthropic_error())

                return Response(
                    stream_with_context(generate()),
                    mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache"},
                )

            return jsonify(service.complete(payload))
        except ProxyError as error:
            return jsonify(error.to_anthropic_error()), error.status_code
        except Exception as exc:  # noqa: BLE001
            _LOGGER.exception("Unhandled proxy error")
            error = ProxyError(
                message=f"Internal proxy error: {exc}",
                status_code=500,
                anthropic_type="api_error",
            )
            return jsonify(error.to_anthropic_error()), error.status_code

    return app
