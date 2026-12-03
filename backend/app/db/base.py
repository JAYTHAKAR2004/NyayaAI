from sqlalchemy.orm import DeclarativeBase

class Base(DeclarativeBase):
    pass

# Import models so Alembic can discover their tables
from app.models.user import User
from app.models.complaint import Complaint