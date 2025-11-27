from jose import jwt
import requests
from flask import current_app, request
from services.auth_utils import verify_jwt


def get_jwt_from_request():
    """
    Extracts the JWT token from the Authorization header in the request.
    """
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return None
    return auth_header.split(" ")[1]

def decode_jwt_from_request():
    """
    Decodes a JWT token from the Authorization header in the request.
    """
    token = get_jwt_from_request()
    if not token:
        return {"Error": "Authorization header must contain Bearer token"}
    return verify_jwt(token)
