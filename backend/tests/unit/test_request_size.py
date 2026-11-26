import pytest
from fastapi import FastAPI, File, UploadFile
from httpx import ASGITransport, AsyncClient

from app.api.middleware.request_size import RequestSizeMiddleware
from app.core.exceptions import register_exception_handlers


@pytest.mark.parametrize("chunked", [False, True])
async def test_large_multipart_is_rejected(chunked):
    app = FastAPI()
    app.add_middleware(RequestSizeMiddleware, max_bytes=512)
    register_exception_handlers(app)

    @app.put("/recording")
    async def receive_recording(file: UploadFile = File(...)):
        return {"size": len(await file.read())}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        small = await client.put("/recording", files={"file": ("test.wav", b"small")})
        assert small.json() == {"size": 5}
        if chunked:
            async def body():
                yield b'--test\r\nContent-Disposition: form-data; name="file"; filename="test.wav"\r\n\r\n'
                yield b"x" * 256
                yield b"x" * 256
                yield b"\r\n--test--\r\n"

            response = await client.put(
                "/recording", content=body(),
                headers={"Content-Type": "multipart/form-data; boundary=test"},
            )
        else:
            response = await client.put("/recording", files={"file": ("test.wav", b"x" * 512)})
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "HTTP_413"
