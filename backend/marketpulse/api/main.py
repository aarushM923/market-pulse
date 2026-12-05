"""FastAPI app: JSON endpoints read by the Next.js frontend.

Run with `make api` (binds to 127.0.0.1 only, so it is not reachable from the network).
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from marketpulse.api.routes import alerts, backtest, curve, dashboard, taylor, tone

app = FastAPI(title="Market Pulse API", version="0.1.0")

# The browser loads the site from :3000 and calls the API on :8000; CORS allows that.
app.add_middleware(
    CORSMiddleware,
    # Any port on this machine (the dev server moves off 3000 if that port is busy).
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_methods=["GET"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


for module in (dashboard, tone, backtest, taylor, alerts, curve):
    app.include_router(module.router, prefix="/api")
