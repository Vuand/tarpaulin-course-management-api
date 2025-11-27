from flask import Blueprint, request, jsonify
from google.cloud import datastore
from flask import current_app

client = datastore.Client()

from services.datastore import (
    get_all_courses,
    get_course,
    create_course,
    update_course,
    delete_course,
    update_enrollment,
    get_course_enrollment,
    get_user,
    get_user_by_sub
)
from services.auth_utils import verify_jwt

courses_bp = Blueprint('courses', __name__)

def unauthorized():
    return {"Error": "Unauthorized"}, 401

def forbidden():
    return {"Error": "You don't have permission on this resource"}, 403

def not_found():
    return {"Error": "Not found"}, 404

def bad_request():
    return {"Error": "The request body is invalid"}, 400

# --- 7. POST /courses (Admin only) ---
@courses_bp.route('/', methods=['POST'])
def create_new_course():
    token = request.headers.get("Authorization", "").replace("Bearer ", "")
    payload = verify_jwt(token)
    if not payload:
        return unauthorized()

    if payload.get("role") != "admin":
        return forbidden()

    data = request.get_json()
    required_fields = ["subject", "number", "title", "term", "instructor_id"]
    if not data or not all(field in data for field in required_fields):
        return bad_request()

    instructor_id = data["instructor_id"]
    instructor = get_user(instructor_id)
    if not instructor or instructor.get("role") != "instructor":
        # Instructor_id doesn't correspond to an instructor
        return bad_request()

    course = create_course(data)
    if not course:
        # If course creation fails due to invalid instructor_id or data
        return bad_request()

    protocol = request.headers.get("X-Forwarded-Proto", "http")
    course["self"] = f"{protocol}://{request.host}/courses/{course['id']}"
    return jsonify(course), 201

# --- 8. GET /courses (Unprotected) ---
@courses_bp.route('/', methods=['GET'])
def get_all_courses_endpoint():
    offset = int(request.args.get("offset", 0))
    limit = int(request.args.get("limit", 3))

    courses, next_url = get_all_courses(offset, limit)
    protocol = request.headers.get("X-Forwarded-Proto", "http")

    for course in courses:
        course["self"] = f"{protocol}://{request.host}/courses/{course['id']}"

    response = {"courses": courses}
    if next_url:
        response["next"] = f"{protocol}://{request.host}{next_url}"
    return jsonify(response), 200

# --- 9. GET /courses/:id (Unprotected) ---
@courses_bp.route('/<int:course_id>', methods=['GET'])
def get_course_details(course_id):
    course = get_course(course_id)
    if not course:
        return not_found()

    protocol = request.headers.get("X-Forwarded-Proto", "http")
    course["self"] = f"{protocol}://{request.host}/courses/{course_id}"
    return jsonify(course), 200

# --- 10. PATCH /courses/:id (Admin only) ---
@courses_bp.route('/<int:course_id>', methods=['PATCH'])
def update_existing_course(course_id):
    token = request.headers.get("Authorization", "").replace("Bearer ", "")
    payload = verify_jwt(token)
    if not payload:
        return unauthorized()

    if payload.get("role") != "admin":
        return forbidden()

    course = get_course(course_id)
    if not course:
        # If course doesn't exist, spec says 403 if user is valid but resource not found
        return forbidden()

    data = request.get_json() or {}
    instructor_id = data.get("instructor_id")
    if instructor_id:
        instructor = get_user(instructor_id)
        if not instructor or instructor.get("role") != "instructor":
            return bad_request()

    updated_course = update_course(course_id, data)
    protocol = request.headers.get("X-Forwarded-Proto", "http")
    updated_course["self"] = f"{protocol}://{request.host}/courses/{course_id}"
    return jsonify(updated_course), 200

# --- 11. DELETE /courses/:id (Admin only) ---
@courses_bp.route('/<int:course_id>', methods=['DELETE'])
def delete_existing_course(course_id):
    token = request.headers.get("Authorization", "").replace("Bearer ", "")
    payload = verify_jwt(token)
    if not payload:
        return unauthorized()

    if payload.get("role") != "admin":
        return forbidden()

    course = get_course(course_id)
    if not course:
        # If course does not exist, return 403 as per spec
        return forbidden()

    # Delete course and enrollment
    success = delete_course(course_id)
    if not success:
        return forbidden()  # If somehow can't delete, treat as resource not found/forbidden.

    return "", 204

# --- 12. PATCH /courses/:id/students (Admin or instructor) ---
@courses_bp.route('/<int:course_id>/students', methods=['PATCH'])
def update_course_enrollment_endpoint(course_id):
    token = request.headers.get("Authorization", "").replace("Bearer ", "")
    payload = verify_jwt(token)
    if not payload:
        return unauthorized()

    if payload.get("role") not in ["admin", "instructor"]:
        return forbidden()

    course = get_course(course_id)
    if not course:
        return forbidden()

    if payload.get("role") == "instructor":
        instructor = get_user_by_sub(payload["sub"])
        if not instructor or instructor["id"] != course["instructor_id"]:
            return forbidden()

    data = request.get_json() or {}
    add_students = data.get("add", [])
    remove_students = data.get("remove", [])

    # Validate enrollment data
    # Conditions for invalid (409):
    # i) No common values between add and remove
    # ii) All values in add/remove are students
    # if fail -> 409 {"Error": "Enrollment data is invalid"}

    # Check common values
    if set(add_students).intersection(set(remove_students)):
        return {"Error": "Enrollment data is invalid"}, 409

    # Check all students are valid and have student role
    for sid in add_students + remove_students:
        s = get_user(sid)
        if not s or s.get("role") != "student":
            return {"Error": "Enrollment data is invalid"}, 409

    success, message = update_enrollment(course_id, add_students, remove_students)
    if not success:
        # If invalid after checks, must be 409
        return {"Error": "Enrollment data is invalid"}, 409

    return "", 200

# --- 13. GET /courses/:id/students (Admin or instructor) ---
@courses_bp.route('/<int:course_id>/students', methods=['GET'])
def get_enrolled_students(course_id):
    token = request.headers.get("Authorization", "").replace("Bearer ", "")
    payload = verify_jwt(token)
    if not payload:
        return unauthorized()

    if payload.get("role") not in ["admin", "instructor"]:
        return forbidden()

    course = get_course(course_id)
    if not course:
        return forbidden()

    if payload.get("role") == "instructor":
        instructor = get_user_by_sub(payload["sub"])
        if not instructor or instructor["id"] != course["instructor_id"]:
            return forbidden()

    # According to the spec, success response is just an array of student IDs
    students = get_course_enrollment(course_id)
    return jsonify(students), 200
