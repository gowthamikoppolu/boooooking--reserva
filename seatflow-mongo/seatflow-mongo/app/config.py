import os

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB = os.getenv("MONGO_DB", "seatflow")
JWT_SECRET = os.getenv("JWT_SECRET", "dev-only-change-me")
JWT_ALG = "HS256"
JWT_TTL_HOURS = 12
HOLD_TTL_MINUTES = int(os.getenv("HOLD_TTL_MINUTES", "10"))
MAX_SEATS_PER_HOLD = 10
