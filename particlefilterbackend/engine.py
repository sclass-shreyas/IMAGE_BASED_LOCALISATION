"""AR Teleop / OSM localization API and dashboard server."""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .motion_api import router, runtime, arcore_runtime


@asynccontextmanager
async def lifespan(app):
    yield
    runtime.stop()
    arcore_runtime.stop()


app = FastAPI(title="AR Teleop OSM Localization", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])
app.include_router(router)
BASE_DIR = Path(__file__).resolve().parent.parent
app.mount("/", StaticFiles(directory=BASE_DIR / "particlefilterfrontend", html=True),
          name="frontend")
