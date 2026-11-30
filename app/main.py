from fastapi import FastAPI
from app.features.search import router as search_router
from app.features.cancellation import router as cancellation_router
from app.features.booking import router as booking_router

app = FastAPI(title="StudyHub Room Booking API")
app.include_router(search_router)
app.include_router(cancellation_router)
app.include_router(booking_router)


@app.get("/health")
def health():
    return {"status": "ok"}