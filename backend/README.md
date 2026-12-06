# AI-Based SmartFuel Backend (Member 1)

**Project Lead (Member 1):** Arittra Sarker  
**Stack:** Python 3.12, FastAPI, SQLAlchemy ORM, SQLite, Pydantic, PyJWT, Pytest

---

## Architecture & Directory Structure

```text
backend/
├── app/
│   ├── main.py                 # FastAPI app factory, CORS, lifespan & router wiring
│   ├── database.py             # SQLAlchemy engine, SessionLocal, Base, schema init & migration
│   ├── core/
│   │   ├── config.py           # Environment configuration and default operational thresholds
│   │   ├── security.py         # PBKDF2-HMAC-SHA256 hashing, HS256 JWT, token revocation
│   │   └── dependencies.py     # get_current_user, get_optional_user, require_role
│   ├── models/                 # 16 SRS SQLAlchemy ORM entities + RevokedToken
│   ├── schemas/                # Pydantic request & response validation schemas
│   ├── routers/                # Modular RESTful routers (/api/auth, /users, /stations, /inventory, /sales, /orders, /delivery, /admin, /ai + legacy compat)
│   ├── services/               # Transactional business logic for all domains
│   ├── ai_integration/         # AIModelProvider contract + rule-based fallback ("Basic estimate")
│   └── utils/                  # UTC datetime utilities, Haversine geo helper, API envelope
├── tests/                      # Pytest suite covering auth, RBAC, stations, inventory, sales, orders, delivery, admin, AI fallback
└── requirements.txt
```

---

## Running the Backend

From the `smartfuel/` project root:

```bash
pip install -r backend/requirements.txt
python seed.py
uvicorn backend.app.main:app --reload
```

Or launch via the compatibility entrypoint:

```bash
python main.py
```

Interactive Swagger UI is available at `http://127.0.0.1:8000/docs`.

---

## Running Tests

From the `smartfuel/` project root:

```bash
pytest -v backend/tests
```

---

## Integrating Member 2's AI Module

Implement `backend.app.ai_integration.interfaces.AIModelProvider` and call `register_ai_provider(provider)` at startup.  
When a trained model is unavailable or historical records are insufficient, the backend automatically returns a rule-based recent-average estimate labeled **`Basic estimate`**. When a trained model responds with sufficient data, the output is labeled **`Prediction`** with `prediction_range` and `last_updated`.
