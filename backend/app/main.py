from fastapi import FastAPI

app = FastAPI(title="KothaBot backend")


@app.get("/health")
async def health() -> dict[str, str]:
    # M4 extends this with a small Supabase query so the keep-alive ping also wakes the database.
    return {"status": "ok"}
