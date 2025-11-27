from .users import users_bp
from .courses import courses_bp
from services.auth_utils import verify_jwt

# Export the blueprints for easier imports elsewhere
__all__ = ["users_bp", "courses_bp"]