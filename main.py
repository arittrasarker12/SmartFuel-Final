from backend.app.main import app
from seed import seed_database

# Ensure database is initialized and seeded when launched via root main.py
seed_database()

if __name__ == "__main__":
    import uvicorn

    print("\n=======================================================")
    print("   Starting SmartFuel Server (FastAPI + SQLAlchemy)")
    print("   Open your browser at: http://127.0.0.1:8000")
    print("   API Docs available at: http://127.0.0.1:8000/docs")
    print("=======================================================\n")
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
