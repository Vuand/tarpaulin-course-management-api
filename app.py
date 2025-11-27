from flask import Flask, request, jsonify, url_for
from werkzeug.middleware.proxy_fix import ProxyFix
from routes.users import users_bp
from routes.courses import courses_bp
from flask_cors import CORS
from dotenv import load_dotenv
import os
import logging
from google.cloud import storage
from services.auth0 import decode_jwt_from_request
from google.cloud import datastore
client = datastore.Client()
import requests

# Load environment variables
load_dotenv()

# Validate critical environment variables
required_env_vars = [
    "GCS_BUCKET", 
    "AUTH0_DOMAIN", 
    "AUTH0_CLIENT_ID", 
    "AUTH0_CLIENT_SECRET", 
    "GOOGLE_APPLICATION_CREDENTIALS",
    "SECRET_KEY"
]

missing_vars = [var for var in required_env_vars if not os.getenv(var)]
if missing_vars:
    raise EnvironmentError(f"Missing required environment variables: {', '.join(missing_vars)}")

# Create Flask app
app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY")

# Apply ProxyFix middleware after defining `app`
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)

# Middleware to handle X-Forwarded-Proto
@app.before_request
def ensure_proper_scheme():
    """
    Ensure URLs respect the X-Forwarded-Proto header.
    """
    if "X-Forwarded-Proto" in request.headers:
        request.environ['wsgi.url_scheme'] = request.headers['X-Forwarded-Proto']

@app.route('/test-datastore', methods=['GET'])
def test_datastore_connection():
    app.logger.info("Route '/test-datastore' called.")
    try:
        # Test Datastore query
        query = client.query(kind="users")  # Replace 'users' with your kind
        results = list(query.fetch(limit=1))  # Fetch one record
        app.logger.info(f"Datastore query executed. Results: {results}")
        
        if results:
            return jsonify({"message": "Successfully connected to Datastore", "sample_user": results[0]}), 200
        else:
            return jsonify({"message": "Connected to Datastore, but no data found in 'users' kind"}), 200
    except Exception as e:
        app.logger.error(f"Failed to connect to Datastore: {str(e)}")
        return jsonify({"message": "Failed to connect to Datastore", "error": str(e)}), 500

@app.route('/datastore-test', methods=['GET'])
def datastore_test():
    kind = "users"  # Replace with your kind (e.g., "courses", "users")
    query = client.query(kind=kind)
    results = list(query.fetch())
    
    # Convert Datastore results into JSON serializable format
    data = []
    for entity in results:
        data.append({
            "id": entity.key.id,  # Include ID if needed
            **entity  # Include all properties in the entity
        })
    return jsonify(data), 200

# Set configuration for the Flask app
app.config["GCS_BUCKET"] = os.getenv("GCS_BUCKET")
app.config["AUTH0_DOMAIN"] = os.getenv("AUTH0_DOMAIN")
app.config["AUTH0_CLIENT_ID"] = os.getenv("AUTH0_CLIENT_ID")
app.config["AUTH0_CLIENT_SECRET"] = os.getenv("AUTH0_CLIENT_SECRET")
app.config["GOOGLE_APPLICATION_CREDENTIALS"] = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")

# Enable CORS for cross-origin requests
CORS(app)

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Google Cloud Datastore client
datastore_client = datastore.Client()

# Home route
@app.route('/')
def home():
    return jsonify({"message": "Welcome to the Assignment API!"}), 200

# Login to generate a JWT
@app.route('/login', methods=['POST'])
def login():
    data = request.get_json()
    username = data.get("username")
    password = data.get("password")

    if not username or not password:
        return jsonify({"Error": "Username and password are required"}), 400

    url = f"https://{app.config['AUTH0_DOMAIN']}/oauth/token"
    payload = {
        "grant_type": "password",
        "username": username,
        "password": password,
        "client_id": app.config["AUTH0_CLIENT_ID"],
        "client_secret": app.config["AUTH0_CLIENT_SECRET"],
        "scope": "openid profile email"
    }

    try:
        response = requests.post(url, json=payload)
        response.raise_for_status()
        response_data = response.json()
        if "id_token" not in response_data:
            return jsonify({"Error": "id_token not included in Auth0 response"}), 500
        return jsonify(response_data), 200
    except requests.exceptions.RequestException as e:
        return jsonify({"Error": f"Failed to authenticate with Auth0: {str(e)}"}), 500

# Decode JWT
@app.route('/decode', methods=['GET'])
def decode_route():
    result = decode_jwt_from_request()
    if "Error" in result:
        return jsonify(result), 400
    return jsonify(result), 200

# Register Blueprints
app.register_blueprint(users_bp, url_prefix="/users")
app.register_blueprint(courses_bp, url_prefix="/courses")

# Error Handlers
@app.errorhandler(400)
def bad_request(error):
    logger.warning(f"400 Bad Request: {error}")
    return {"Error": "The request body is invalid"}, 400

@app.errorhandler(401)
def unauthorized(error):
    logger.warning(f"401 Unauthorized: {error}")
    return {"Error": "Unauthorized"}, 401

@app.errorhandler(403)
def forbidden(error):
    logger.warning(f"403 Forbidden: {error}")
    return {"Error": "You don't have permission on this resource"}, 403

@app.errorhandler(404)
def not_found(error):
    logger.warning(f"404 Not Found: {error}")
    return {"Error": "Not found"}, 404

@app.errorhandler(500)
def internal_server_error(error):
    logger.error(f"500 Internal Server Error: {error}")
    return {"Error": "An internal error occurred"}, 500

# Health Check Endpoint
@app.route("/health", methods=["GET"])
def health_check():
    return {"status": "OK"}, 200

@app.route('/favicon.ico')
def favicon():
    return '', 204

# Entry point for application
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 8080)), debug=os.getenv("DEBUG", "false").lower() == "true")
