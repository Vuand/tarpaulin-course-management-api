from jose import jwt, JWTError, ExpiredSignatureError
import requests
from flask import current_app
from services.datastore import get_user_by_sub  # Ensure this function fetches user by sub


class AuthError(Exception):
    """Custom exception for authentication errors."""
    def __init__(self, error, status_code):
        super().__init__(error)
        self.error = error
        self.status_code = status_code


def verify_jwt(token):
    """
    Validates a JWT token using Auth0 public keys, fetches user roles, and returns the decoded payload.
    """
    try:
        current_app.logger.info(f"Starting JWT verification for token: {token}")

        # Fetch JWKS
        jwks_url = f"https://{current_app.config['AUTH0_DOMAIN']}/.well-known/jwks.json"
        current_app.logger.info(f"Fetching JWKS from {jwks_url}")
        jwks = requests.get(jwks_url).json()

        # Get unverified header and validate key ID
        unverified_header = jwt.get_unverified_header(token)
        if "kid" not in unverified_header:
            current_app.logger.error(f"Missing 'kid' in JWT header: {unverified_header}")
            raise AuthError({"code": "invalid_header", "description": "Missing 'kid' in JWT header"}, 401)

        # Find RSA key
        rsa_key = next((key for key in jwks["keys"] if key["kid"] == unverified_header["kid"]), None)
        if not rsa_key:
            current_app.logger.error(f"RSA key not found for token: {token}")
            raise AuthError({"code": "invalid_key", "description": "Key not found"}, 401)

        # Decode the token
        decoded = jwt.decode(
            token,
            rsa_key,
            algorithms=["RS256"],
            audience=current_app.config["AUTH0_CLIENT_ID"],
            issuer=f"https://{current_app.config['AUTH0_DOMAIN']}/",
        )
        current_app.logger.info(f"JWT decoded successfully. Payload: {decoded}")

        # Fetch user role and attach to payload
        user_entity = get_user_by_sub(decoded["sub"])
        if not user_entity:
            current_app.logger.error(f"No user found for sub: {decoded['sub']}")
            raise AuthError({"code": "user_not_found", "description": "User not found"}, 404)

        decoded["role"] = user_entity["role"]
        current_app.logger.info(f"JWT verification succeeded. User role: {decoded['role']}")
        return decoded

    except ExpiredSignatureError:
        current_app.logger.error(f"JWT token has expired: {token}")
        raise AuthError({"code": "token_expired", "description": "Token is expired"}, 401)
    except JWTError as e:
        current_app.logger.error(f"JWT verification failed: {str(e)}. Token: {token}")
        raise AuthError({"code": "invalid_token", "description": "Error decoding token headers."}, 401)
    except requests.RequestException as e:
        current_app.logger.error(f"Error fetching JWKS: {str(e)}")
        raise AuthError({"code": "jwks_fetch_error", "description": "Error fetching JWKS"}, 500)
    except Exception as e:
        current_app.logger.error(f"Unexpected error during JWT verification: {str(e)}. Token: {token}")
        raise AuthError({"code": "unexpected_error", "description": str(e)}, 500)

