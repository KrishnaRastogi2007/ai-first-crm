import json
import logging

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.middleware.request_id import RequestIDMiddleware
from app.api.middleware.request_timing import RESPONSE_TIME_HEADER, RequestTimingMiddleware
from app.core.exceptions import register_exception_handlers
from app.core.logging import JSONFormatter, RequestIDFilter


@pytest.mark.parametrize("status_code", [200, 403, 500])
def test_request_timing_response_and_log(status_code, caplog):
    app = FastAPI()
    app.add_middleware(RequestTimingMiddleware)
    app.add_middleware(RequestIDMiddleware)
    register_exception_handlers(app)

    @app.get("/items/{item_id}")
    def read_item(item_id: int):
        if status_code == 500:
            raise RuntimeError("Test server error")
        if status_code == 403:
            raise HTTPException(status_code=403)
        return {"id": item_id}

    logger_name = "app.api.middleware.request_timing"
    request_id_filter = RequestIDFilter()
    caplog.handler.addFilter(request_id_filter)
    try:
        with caplog.at_level(logging.INFO, logger=logger_name):
            with TestClient(app, raise_server_exceptions=False) as client:
                response = client.get("/items/123?token=secret")
    finally:
        caplog.handler.removeFilter(request_id_filter)

    assert response.status_code == status_code
    assert float(response.headers[RESPONSE_TIME_HEADER]) >= 0
    record = next(record for record in caplog.records if record.name == logger_name)
    data = json.loads(JSONFormatter().format(record))
    assert data["http_status"] == status_code
    assert data["http_method"] == "GET"
    assert data["http_route"] == "/items/{item_id}"
    assert data["duration_ms"] >= 0
    assert data["request_id"] == response.headers["X-Request-ID"]
    assert "secret" not in json.dumps(data)
