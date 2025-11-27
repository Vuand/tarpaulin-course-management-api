from google.cloud import datastore
from flask import current_app


# Initialize Datastore client
client = datastore.Client()

# --- User-related operations ---
def get_user(user_id):
    """
    Retrieve a user by their ID from Google Datastore.
    """
    key = client.key("users", user_id)
    user_entity = client.get(key)
    
    if not user_entity:
        return None

    # Convert the entity to a dictionary and include the ID
    user = dict(user_entity)
    user["id"] = user_entity.id  # Extract the ID from the Datastore key
    return user



def get_user_by_sub(sub):
    """
    Retrieve a user from Datastore by their Auth0 sub.
    """
    query = client.query(kind="users")
    query.add_filter("sub", "=", sub.strip())  # Normalize input sub to ensure match
    results = list(query.fetch())
    if results:
        user_entity = results[0]
        # Convert entity to dictionary
        user = dict(user_entity)
        user["id"] = user_entity.key.id

        # Normalize fields
        user["role"] = user.get("role", "").strip()  # Remove trailing spaces from role
        user["sub"] = user.get("sub", "").strip()    # Remove trailing spaces from sub

        current_app.logger.info(f"Fetched and normalized user by sub: {user}")
        return user

    current_app.logger.error(f"No user found with sub: {sub}")
    return None

def get_all_users():
    """Retrieve all users in the system."""
    query = client.query(kind='users')
    users = []
    for entity in query.fetch():
        # Only include the necessary properties
        users.append({
            "id": entity.key.id,  # Ensure `id` is included
            "sub": entity.get("sub"),
            "role": entity.get("role", "").strip().lower()  # Normalize `role`
        })
    return users

def update_user_avatar(user_id):
    """Set the avatar flag for a specific user."""
    key = client.key('users', user_id)
    user = client.get(key)
    if not user:
        print(f"User with ID {user_id} not found.")
        return None
    user["has_avatar"] = True  # Set avatar flag
    client.put(user)
    print(f"Avatar updated for user ID {user_id}.")
    return user

def delete_user_avatar(user_id):
    """Unset the avatar flag for a specific user."""
    key = client.key('users', user_id)
    user = client.get(key)
    if not user:
        print(f"User with ID {user_id} not found.")
        return None
    user["has_avatar"] = False  # Unset avatar flag
    client.put(user)
    print(f"Avatar removed for user ID {user_id}.")
    return user

# --- Course-related operations ---
def create_course(course_data):
    """Create a new course in Datastore."""
    instructor_key = client.key('users', course_data['instructor_id'])
    instructor = client.get(instructor_key)
    if not instructor or instructor.get("role") != "instructor":
        print(f"Invalid instructor ID {course_data['instructor_id']}.")
        return None

    entity = datastore.Entity(client.key('courses'))
    entity.update(course_data)
    client.put(entity)

    print(f"Course created: ID={entity.key.id}, subject={entity['subject']}.")
    return {
        "id": entity.key.id,
        "subject": entity["subject"],
        "number": entity["number"],
        "title": entity["title"],
        "term": entity["term"],
        "instructor_id": entity["instructor_id"]
    }

def get_all_courses(offset=0, limit=3):
    """Retrieve all courses with pagination."""
    query = client.query(kind='courses')
    query.order = ["subject"]
    query_iter = query.fetch(offset=offset, limit=limit)

    courses = []
    for course in query_iter:
        courses.append({
            "id": course.key.id,
            "subject": course["subject"],
            "number": course["number"],
            "title": course["title"],
            "term": course["term"],
            "instructor_id": course["instructor_id"]
        })

    next_url = None
    if len(courses) == limit:
        next_offset = offset + limit
        next_url = f"/courses?offset={next_offset}&limit={limit}"

    print(f"Retrieved {len(courses)} courses.")
    return courses, next_url

def get_course(course_id):
    """Retrieve a specific course by ID."""
    key = client.key('courses', course_id)
    course = client.get(key)
    if not course:
        print(f"Course with ID {course_id} not found.")
        return None

    print(f"Course retrieved: ID={course.key.id}, subject={course['subject']}.")
    return {
        "id": course.key.id,
        "subject": course["subject"],
        "number": course["number"],
        "title": course["title"],
        "term": course["term"],
        "instructor_id": course["instructor_id"]
    }

def update_course(course_id, course_data):
    """Update a specific course."""
    key = client.key('courses', course_id)
    course = client.get(key)
    if not course:
        print(f"Course with ID {course_id} not found.")
        return None

    instructor_id = course_data.get("instructor_id")
    if instructor_id:
        instructor_key = client.key('users', instructor_id)
        instructor = client.get(instructor_key)
        if not instructor or instructor.get("role") != "instructor":
            print(f"Invalid instructor ID {instructor_id}.")
            return None

    course.update(course_data)
    client.put(course)
    print(f"Course updated: ID={course.key.id}.")
    return {
        "id": course.key.id,
        "subject": course["subject"],
        "number": course["number"],
        "title": course["title"],
        "term": course["term"],
        "instructor_id": course["instructor_id"]
    }

def delete_course(course_id):
    """Delete a specific course."""
    key = client.key('courses', course_id)
    course = client.get(key)
    if not course:
        print(f"Course with ID {course_id} not found.")
        return False
    client.delete(key)
    print(f"Course with ID {course_id} deleted.")
    return True

def update_enrollment(course_id, add_students, remove_students):
    """Enroll or disenroll students in a course."""
    key = client.key('courses', course_id)
    course = client.get(key)
    if not course:
        print(f"Course with ID {course_id} not found.")
        return False, "Course not found"

    enrolled_students = set(course.get("students", []))

    for student_id in add_students + remove_students:
        student_key = client.key('users', student_id)
        student = client.get(student_key)
        if not student or student.get("role") != "student":
            print(f"Invalid student ID: {student_id}")
            return False, f"Invalid student ID: {student_id}"

    enrolled_students.update(add_students)
    enrolled_students.difference_update(remove_students)

    course["students"] = list(enrolled_students)
    client.put(course)
    print(f"Enrollment updated for course ID {course_id}.")
    return True, "Enrollment updated successfully"

def get_course_enrollment(course_id):
    """Retrieve all students enrolled in a course."""
    key = client.key('courses', course_id)
    course = client.get(key)
    if not course:
        print(f"Course with ID {course_id} not found.")
        return None

    enrolled_students = course.get("students", [])
    print(f"Students enrolled in course ID {course_id}: {enrolled_students}")
    return {"students": enrolled_students}

def get_user_courses(user_id, role):
    """Retrieve all courses associated with a user based on their role."""
    query = client.query(kind='courses')

    if role == "instructor":
        query.add_filter("instructor_id", "=", user_id)
    elif role == "student":
        query.add_filter("students", "=", user_id)

    courses = []
    for course in query.fetch():
        courses.append({
            "id": course.key.id,
            "subject": course["subject"],
            "number": course["number"],
            "title": course["title"],
            "term": course["term"]
        })
    print(f"Retrieved {len(courses)} courses for user ID {user_id} with role {role}.")
    return courses

def validate_course_data(course_data):
    """Ensure course_data contains all required fields."""
    required_fields = ["subject", "number", "title", "term", "instructor_id"]
    if not all(field in course_data for field in required_fields):
        print("Course data is missing required fields.")
        return False
    return True

def normalize_all_users():
    """
    Normalize all user data in the Datastore by ensuring roles are properly formatted
    (e.g., no extra spaces in 'role' field).
    """
    query = client.query(kind="users")
    users = list(query.fetch())
    normalized_count = 0

    for user_entity in users:
        # Fetch the current role and normalize it
        role = user_entity.get("role", "")
        normalized_role = role.strip()  # Remove any leading or trailing spaces
        
        if role != normalized_role:
            # Update the role if it's not normalized
            user_entity["role"] = normalized_role
            client.put(user_entity)
            normalized_count += 1
            print(f"Normalized user ID {user_entity.key.id}: '{role}' -> '{normalized_role}'")
    
    print(f"Normalization complete. {normalized_count} user(s) updated.")
    
