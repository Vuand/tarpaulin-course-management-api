from flask import Blueprint, request, jsonify, Response, current_app
from google.cloud import storage
from google.cloud import datastore
from google.api_core.exceptions import NotFound
storage_client = storage.Client()  # Initialize the client here
from services.auth_utils import AuthError

# Initialize Datastore client
client = datastore.Client()

from services.datastore import (
    get_user,
    get_all_users,
    update_user_avatar,
    delete_user_avatar,
    get_user_courses
)
from services.auth_utils import verify_jwt
import os
import requests

# Initialize Datastore client
client = datastore.Client()

users_bp = Blueprint('users', __name__)



# --- 1. POST /users/login ---
@users_bp.route('/login', methods=['POST'])
def user_login():
    """
    Endpoint to log in a user and obtain a JWT from Auth0.
    """
    data = request.get_json()
    username = data.get("username")
    password = data.get("password")

    if not username or not password:
        return {"Error": "The request body is invalid"}, 400

    # Use Auth0 to generate a JWT
    url = f"https://{os.getenv('AUTH0_DOMAIN')}/oauth/token"
    payload = {
        "grant_type": "password",
        "username": username,
        "password": password,
        "client_id": os.getenv("AUTH0_CLIENT_ID"),
        "client_secret": os.getenv("AUTH0_CLIENT_SECRET"),
        "scope": "openid profile email"
    }

    try:
        response = requests.post(url, json=payload)
        if response.status_code != 200:
            return {"Error": "Unauthorized"}, 401

        response_data = response.json()
        if "id_token" not in response_data:
            return {"Error": "Unauthorized"}, 401

        # Return the id_token as "token"
        return jsonify({"token": response_data["id_token"]}), 200
    except requests.RequestException as e:
        current_app.logger.error(f"Failed to authenticate with Auth0: {e}")
        return {"Error": "Internal server error"}, 500

# --- 2. GET /users ---
@users_bp.route('/', methods=['GET'], strict_slashes=False)
def get_users():
    """
    Endpoint to retrieve all users. Requires admin role.
    """
    current_app.logger.info("GET /users endpoint called.")

    # Check for the Authorization header
    token = request.headers.get("Authorization", "")
    if not token:
        current_app.logger.error("Authorization header is missing.")
        return {"Error": "Unauthorized"}, 401

    if not token.startswith("Bearer "):
        current_app.logger.error("Authorization header is malformed: %s", token)
        return {"Error": "Unauthorized"}, 401

    # Extract the token
    token = token.replace("Bearer ", "")
    current_app.logger.info("Authorization token extracted: %s", token)

    try:
        # Verify the JWT
        payload = verify_jwt(token)
        current_app.logger.info("JWT decoded successfully. Payload: %s", payload)

        # Check for admin role
        if payload.get("role") != "admin":
            current_app.logger.error("User does not have admin role. Role: %s", payload.get("role"))
            return {"Error": "You don't have permission on this resource"}, 403

        # Fetch all users
        users = get_all_users()
        current_app.logger.info("Fetched %d users from Datastore.", len(users))
        return jsonify(users), 200

    except AuthError as e:
        current_app.logger.error("Authorization error: %s", e.error["description"])
        return {"Error": e.error["description"]}, e.status_code

    except Exception as e:
        current_app.logger.error("Unexpected error: %s", str(e))
        return {"Error": "Internal Server Error"}, 500


# --- 3. GET /users/<id> ---
@users_bp.route('/<int:user_id>', methods=['GET'])
def get_user_details(user_id):
    """
    Endpoint to retrieve a user's details. Only accessible by the user or an admin.
    """
    # Log the request
    current_app.logger.info(f"GET /users/{user_id} endpoint called.")

    # Extract the Authorization token
    token = request.headers.get("Authorization", "")
    if not token or not token.startswith("Bearer "):
        current_app.logger.error("Missing or malformed Authorization header.")
        return {"Error": "Unauthorized"}, 401

    token = token.replace("Bearer ", "")

    # Verify the JWT and handle errors
    try:
        payload = verify_jwt(token)
    except AuthError as e:
        current_app.logger.error(f"JWT verification failed: {e.error}")
        return {"Error": "Unauthorized"}, 401

    # Fetch the user from the datastore
    user = get_user(user_id)  
    if not user:
        current_app.logger.error(f"User with ID {user_id} not found.")
        return {"Error": "Not found"}, 404

    # Check permissions: Admin or the user themselves
    if payload["sub"] != user["sub"] and payload.get("role") != "admin":
        current_app.logger.error(
            f"Access denied. User {payload['sub']} with role {payload.get('role')} "
            f"is not authorized to access user {user_id}."
        )
        return {"Error": "You don't have permission on this resource"}, 403

    # Construct the response
    response = {
        "id": user["id"],
        "sub": user["sub"],
        "role": user["role"]
    }

    # Include avatar_url if the user has an avatar
    if user.get("has_avatar"):
        response["avatar_url"] = f"http://{request.host}/users/{user_id}/avatar"

    # Include courses for students or instructors
    if user["role"] in ["student", "instructor"]:
        try:
            courses = get_user_courses(user_id, user["role"])  
            response["courses"] = [
                f"http://{request.host}/courses/{course['id']}" for course in courses
            ]
        except Exception as e:
            current_app.logger.error(f"Error fetching courses for user {user_id}: {e}")
            return {"Error": "Internal Server Error"}, 500

    # Return the user's details
    current_app.logger.info(f"Successfully retrieved details for user {user_id}.")
    return jsonify(response), 200


# --- 4. POST /users/<id>/avatar ---
@users_bp.route('/<int:user_id>/avatar', methods=['POST'])
def create_update_avatar(user_id):
    """
    Create or update a user's avatar by uploading a file to Google Cloud Storage.
    """
    current_app.logger.info("Processing avatar upload for user_id: %s", user_id)

    # Extract and verify JWT
    token = request.headers.get("Authorization", "").replace("Bearer ", "")
    payload = verify_jwt(token)

    if not payload:
        current_app.logger.error("Unauthorized: Missing or invalid JWT.")
        return {"Error": "Unauthorized"}, 401

    user = get_user(user_id)
    if not user:
        current_app.logger.error("User not found: %s", user_id)
        return {"Error": "Not found"}, 404

    if payload["sub"] != user["sub"]:
        current_app.logger.error("Permission denied: JWT sub does not match user sub.")
        return {"Error": "You don't have permission on this resource"}, 403

    # Check for 'file' in request
    if 'file' not in request.files:
        current_app.logger.error("File key is missing in the request.")
        return {"Error": "The request body is invalid"}, 400

    file = request.files['file']
    if not file or file.filename == '':
        current_app.logger.error("Uploaded file is empty.")
        return {"Error": "The request body is invalid"}, 400

    try:
        # Save file to GCS
        bucket_name = os.getenv("GCS_BUCKET")
        storage_client = storage.Client()
        bucket = storage_client.bucket(bucket_name)
        blob = bucket.blob(f"avatars/{user_id}.png")
        file.seek(0)
        blob.upload_from_file(file, content_type="image/png")
        current_app.logger.info("Avatar successfully uploaded to GCS.")

        # Update user metadata
        update_user_avatar(user_id)
    except Exception as e:
        current_app.logger.error(f"Error uploading file to GCS: {e}")
        return {"Error": "Internal server error"}, 500

    # Return avatar URL
    app_url = request.host_url.rstrip('/')
    avatar_url = f"{app_url}/users/{user_id}/avatar"
    return jsonify({"avatar_url": avatar_url}), 200





# --- 5. GET /users/<id>/avatar ---
@users_bp.route('/<int:user_id>/avatar', methods=['GET'])
def get_avatar(user_id):
    """
    Retrieve a user's avatar from Google Cloud Storage.
    """
    # Extract and verify the Authorization token
    token = request.headers.get("Authorization", "")
    if not token or not token.startswith("Bearer "):
        current_app.logger.error("Missing or malformed Authorization header.")
        return {"Error": "Unauthorized"}, 401

    token = token.replace("Bearer ", "")

    # Verify the JWT and handle exceptions
    try:
        payload = verify_jwt(token)
    except AuthError as e:
        current_app.logger.error(f"JWT verification failed: {e.error}")
        return {"Error": "Unauthorized"}, 401

    # Fetch the user from the datastore
    user = get_user(user_id)  
    if not user:
        current_app.logger.error(f"User with ID {user_id} not found.")
        return {"Error": "Not found"}, 404

    # Check permissions: User themselves
    if payload["sub"] != user["sub"]:
        current_app.logger.error(
            f"Access denied. User {payload['sub']} is not authorized to access avatar for user {user_id}."
        )
        return {"Error": "You don't have permission on this resource"}, 403

    # Check if the user has an avatar
    if not user.get("has_avatar"):
        current_app.logger.error(f"User {user_id} does not have an avatar.")
        return {"Error": "Not found"}, 404

    # Retrieve the avatar from Google Cloud Storage
    bucket_name = os.getenv("GCS_BUCKET")
    try:
        storage_client = storage.Client()
        bucket = storage_client.bucket(bucket_name)
        blob = bucket.blob(f"avatars/{user_id}.png")

        # Check if the avatar exists in GCS
        if not blob.exists():
            current_app.logger.error(f"Avatar file for user {user_id} not found in storage.")
            return {"Error": "Not found"}, 404

        # Serve the file
        file_data = blob.download_as_bytes()
        current_app.logger.info(f"Successfully retrieved avatar for user {user_id}.")
        return Response(file_data, mimetype="image/png")
    except Exception as e:
        current_app.logger.error(f"Error retrieving avatar for user {user_id}: {str(e)}")
        return {"Error": "Internal server error"}, 500



# --- 6. DELETE /users/<id>/avatar ---
@users_bp.route('/<int:user_id>/avatar', methods=['DELETE'])
def delete_avatar(user_id):
    """
    Delete a user's avatar from Google Cloud Storage.
    """
    # Extract and verify the Authorization token
    token = request.headers.get("Authorization", "")
    if not token or not token.startswith("Bearer "):
        current_app.logger.error("Missing or malformed Authorization header.")
        return {"Error": "Unauthorized"}, 401

    token = token.replace("Bearer ", "")

    # Verify the JWT and handle exceptions
    try:
        payload = verify_jwt(token)
    except AuthError as e:
        current_app.logger.error(f"JWT verification failed: {e.error}")
        return {"Error": "Unauthorized"}, 401

    # Fetch the user from the datastore
    user = get_user(user_id)  
    if not user:
        current_app.logger.error(f"User with ID {user_id} not found.")
        return {"Error": "Not found"}, 404

    # Check permissions: User themselves
    if payload["sub"] != user["sub"]:
        current_app.logger.error(
            f"Access denied. User {payload['sub']} is not authorized to delete avatar for user {user_id}."
        )
        return {"Error": "You don't have permission on this resource"}, 403

    # Delete the avatar from Google Cloud Storage
    bucket_name = os.getenv("GCS_BUCKET")
    try:
        storage_client = storage.Client()
        bucket = storage_client.bucket(bucket_name)
        blob = bucket.blob(f"avatars/{user_id}.png")

        # Check if the avatar exists before attempting to delete it
        if not blob.exists():
            current_app.logger.info(f"No avatar found for user {user_id} to delete.")
            return {"Error": "Not found"}, 404

        # Delete the avatar
        blob.delete()
        delete_user_avatar(user_id)
        current_app.logger.info(f"Avatar deleted for user {user_id}.")
    except Exception as e:
        current_app.logger.error(f"Error deleting avatar for user {user_id}: {str(e)}")
        return {"Error": "Internal server error"}, 500

    return "", 204
