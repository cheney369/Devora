from fastapi import FastAPI

app = FastAPI()


@app.get("/players")
def players() -> list[dict[str, str]]:
    return []
