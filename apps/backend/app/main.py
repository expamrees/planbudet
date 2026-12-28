from fastapi import FastAPI
from app.health import router
from app.source_api import router as source_router
from app.ingestion.api import router as ingestion_router
from app.normalization.api import router as normalization_router
from app.editor import router as editor_router
from app.offers import router as offers_router
from app.analytics import router as analytics_router
from app.catalog_feedback import router as catalog_feedback_router

app = FastAPI(title="Куда сходить в Петербурге", version="0.1.0")
app.include_router(router)
app.include_router(source_router)
app.include_router(ingestion_router)
app.include_router(normalization_router)
app.include_router(editor_router)
app.include_router(offers_router)
app.include_router(analytics_router)
app.include_router(catalog_feedback_router)

from app.threads_copy import router as threads_copy_router
from app.content_media import router as content_media_router
from app.event_research import router as event_research_router

app.include_router(threads_copy_router)
app.include_router(content_media_router)
app.include_router(event_research_router)

from app.postmypost import router as postmypost_router
app.include_router(postmypost_router)

from app.content_auto import router as content_auto_router
app.include_router(content_auto_router)

from app.editorial_week import router as editorial_week_router
app.include_router(editorial_week_router)
