from sqlalchemy.orm import DeclarativeBase

class Base(DeclarativeBase):
    pass

# Register all database models
from app.models.user import User
from app.models.complaint import Complaint
from app.models.legal_provision import LegalProvision