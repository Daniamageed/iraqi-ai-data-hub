from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import get_settings
from .routers import auth, chat, insights, media, records
from .security import access

app = FastAPI(title="Iraqi AI Data Hub API", version="1.0.0", docs_url="/api/docs",
              openapi_url="/api/openapi.json", redoc_url=None)
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in get_settings().cors_origins.split(",")],
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def protect(request: Request, call_next):
    # A custom header forces a CORS preflight, which blocks cross-site form posts.
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("x-requested-with") != "hub":
        return JSONResponse({"detail": "Missing X-Requested-With header"}, status_code=403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


app.include_router(auth.router, prefix="/api")
for router in (records.router, media.router, chat.router, insights.router):
    app.include_router(router, prefix="/api", dependencies=[Depends(access)])


@app.get("/api/health")
def health():
    return {"status": "ok"}
