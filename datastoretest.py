from flask import Flask
from google.cloud import datastore
from google.cloud import storage

from services.datastore import get_user_by_sub, get_user, normalize_all_users

# Initialize the Flask app
app = Flask(__name__)

# Initialize the Datastore client
client = datastore.Client()

def fetch_all_entities(kind):
    """
    Fetches and prints all entities of a specified kind from Datastore.
    """
    print(f"Fetching all entities of kind '{kind}'...")
    query = client.query(kind=kind)
    results = list(query.fetch())
    if not results:
        print(f"No entities found for kind '{kind}'.")
        return
    
    for entity in results:
        print(f"Entity ID: {entity.key.id}, Properties: {dict(entity)}")


def test_query_sub():
    """
    Tests querying the 'users' kind for a specific 'sub' value.
    """
    sub_value = "auth0|6753de4544df616669d2f6a4"
    print(f"Querying for user with sub: '{sub_value}'...")
    query = client.query(kind="users")
    query.add_filter("sub", "=", sub_value)
    results = list(query.fetch())
    if results:
        print(f"User found: ID={results[0].key.id}, Properties={dict(results[0])}")
    else:
        print(f"No user found with sub '{sub_value}'.")


def test_bucket_access(bucket_name):
    """
    Tests access to a Google Cloud Storage bucket.
    """
    try:
        storage_client = storage.Client()
        bucket = storage_client.bucket(bucket_name)
        if bucket.exists():
            print(f"Bucket '{bucket_name}' is accessible.")
        else:
            print(f"Bucket '{bucket_name}' does not exist or is not accessible.")
    except Exception as e:
        print(f"Error accessing bucket: {e}")


def test_get_user():
    """
    Tests the `get_user` function.
    """
    with app.app_context():  # Enter application context
        user_id = 5635008819625984  # Replace with a valid user ID for your Datastore
        user = get_user(user_id)
        if user:
            assert user["role"] == "admin", "Role should be normalized"
            assert user["sub"] == "auth0|6753de4544df616669d2f6a4", "Sub should be normalized"
            print("get_user passed.")
        else:
            print(f"User with ID {user_id} not found.")


def test_get_user_by_sub():
    """
    Tests the `get_user_by_sub` function.
    """
    with app.app_context():  # Enter application context
        sub_value = "auth0|6753de4544df616669d2f6a4"  # Replace with a valid sub for your Datastore
        user = get_user_by_sub(sub_value)
        if user:
            assert user["role"] == "admin", "Role should be normalized"
            assert user["sub"] == sub_value, "Sub should be normalized"
            print("get_user_by_sub passed.")
        else:
            print(f"User with sub '{sub_value}' not found.")


def test_normalize_all_users():
    """
    Tests the `normalize_all_users` function.
    """
    with app.app_context():  # Enter application context
        normalize_all_users()
        print("All user data normalized.")


# Run tests
if __name__ == "__main__":
    # Test fetching all users
    fetch_all_entities("users")

    # Test querying a specific user by sub
    test_query_sub()

    # Test accessing a bucket
    test_bucket_access("user-avatar-bucket")  # Replace with your actual bucket name

    # Test retrieving a user by ID
    test_get_user()

    # Test retrieving a user by sub
    test_get_user_by_sub()

    # Test normalizing user data
    test_normalize_all_users()
