import sqlite3
from datetime import datetime

DATABASE = 'nti_courses.db'


def get_db():
    """Return a new SQLite connection with row_factory and foreign_keys enabled."""
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def create_tables():
    """Create users, courses and enrollments tables if they do not exist."""
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS courses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT,
                instructor TEXT,
                duration_hours REAL NOT NULL DEFAULT 0,
                is_test_data INTEGER NOT NULL DEFAULT 0
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS enrollments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                course_id INTEGER NOT NULL,
                enrolled_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id),
                FOREIGN KEY (course_id) REFERENCES courses(id),
                UNIQUE(user_id, course_id)
            )
        """)
        conn.commit()
    finally:
        conn.close()


# -------------------------- User CRUD --------------------------

def create_user(username, email, password_hash):
    """Create a new user. Returns the new user id."""
    if not username or not email or not password_hash:
        raise ValueError("username, email and password_hash are required")
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO users (username, email, password_hash, created_at) "
            "VALUES (?, ?, ?, ?)",
            (username, email, password_hash, datetime.utcnow().isoformat())
        )
        conn.commit()
        return cur.lastrowid
    except sqlite3.IntegrityError as exc:
        raise ValueError(f"User already exists: {exc}")
    finally:
        conn.close()


def get_user_by_id(user_id):
    """Return a user row by id or None."""
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM users WHERE id = ?", (user_id,))
        return cur.fetchone()
    finally:
        conn.close()


def get_user_by_username(username):
    """Return a user row by username or None."""
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM users WHERE username = ?", (username,))
        return cur.fetchone()
    finally:
        conn.close()


def get_user_by_email(email):
    """Return a user row by email or None."""
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM users WHERE email = ?", (email,))
        return cur.fetchone()
    finally:
        conn.close()


def get_all_users():
    """Return all users."""
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM users ORDER BY id")
        return cur.fetchall()
    finally:
        conn.close()


def update_user(user_id, username=None, email=None, password_hash=None):
    """Update fields of a user. Returns rowcount."""
    fields = []
    params = []
    if username is not None:
        fields.append("username = ?")
        params.append(username)
    if email is not None:
        fields.append("email = ?")
        params.append(email)
    if password_hash is not None:
        fields.append("password_hash = ?")
        params.append(password_hash)
    if not fields:
        return 0
    params.append(user_id)
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute(
            f"UPDATE users SET {', '.join(fields)} WHERE id = ?",
            params
        )
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


def delete_user(user_id):
    """Delete a user by id. Returns rowcount."""
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


# -------------------------- Course CRUD --------------------------

def create_course(title, description, instructor, duration_hours, is_test_data=False):
    """Create a new course. Returns the new course id."""
    if not title:
        raise ValueError("title is required")
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO courses (title, description, instructor, duration_hours, is_test_data) "
            "VALUES (?, ?, ?, ?, ?)",
            (title, description, instructor, float(duration_hours), 1 if is_test_data else 0)
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def get_course_by_id(course_id):
    """Return a course row by id or None."""
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM courses WHERE id = ?", (course_id,))
        return cur.fetchone()
    finally:
        conn.close()


def get_all_courses(only_test_data=False):
    """Return all courses, optionally filtered by is_test_data."""
    conn = get_db()
    try:
        cur = conn.cursor()
        if only_test_data:
            cur.execute("SELECT * FROM courses WHERE is_test_data = 1 ORDER BY id")
        else:
            cur.execute("SELECT * FROM courses ORDER BY id")
        return cur.fetchall()
    finally:
        conn.close()


def update_course(course_id, title=None, description=None, instructor=None,
                  duration_hours=None, is_test_data=None):
    """Update fields of a course. Returns rowcount."""
    fields = []
    params = []
    if title is not None:
        fields.append("title = ?")
        params.append(title)
    if description is not None:
        fields.append("description = ?")
        params.append(description)
    if instructor is not None:
        fields.append("instructor = ?")
        params.append(instructor)
    if duration_hours is not None:
        fields.append("duration_hours = ?")
        params.append(float(duration_hours))
    if is_test_data is not None:
        fields.append("is_test_data = ?")
        params.append(1 if is_test_data else 0)
    if not fields:
        return 0
    params.append(course_id)
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute(
            f"UPDATE courses SET {', '.join(fields)} WHERE id = ?",
            params
        )
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


def delete_course(course_id):
    """Delete a course by id. Returns rowcount."""
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM courses WHERE id = ?", (course_id,))
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


# -------------------------- Enrollment CRUD --------------------------

def enroll_user(user_id, course_id):
    """Enroll a user in a course. Returns the new enrollment id."""
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO enrollments (user_id, course_id, enrolled_at) "
            "VALUES (?, ?, ?)",
            (user_id, course_id, datetime.utcnow().isoformat())
        )
        conn.commit()
        return cur.lastrowid
    except sqlite3.IntegrityError as exc:
        raise ValueError(f"Enrollment already exists or invalid keys: {exc}")
    finally:
        conn.close()


def get_enrollment_by_id(enrollment_id):
    """Return an enrollment row by id or None."""
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM enrollments WHERE id = ?", (enrollment_id,))
        return cur.fetchone()
    finally:
        conn.close()


def get_enrollments_for_user(user_id):
    """Return all enrollments for a user with course title and duration using JOIN."""
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT e.id, e.user_id, e.course_id, e.enrolled_at,
                   c.title AS course_title, c.duration_hours
            FROM enrollments e
            JOIN courses c ON e.course_id = c.id
            WHERE e.user_id = ?
            ORDER BY e.enrolled_at DESC
            """,
            (user_id,)
        )
        return cur.fetchall()
    finally:
        conn.close()


def get_enrollments_for_course(course_id):
    """Return all enrollments for a course."""
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM enrollments WHERE course_id = ? ORDER BY enrolled_at DESC",
            (course_id,)
        )
        return cur.fetchall()
    finally:
        conn.close()


def is_enrolled(user_id, course_id):
    """Return True if the user is enrolled in the course."""
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT 1 FROM enrollments WHERE user_id = ? AND course_id = ?",
            (user_id, course_id)
        )
        return cur.fetchone() is not None
    finally:
        conn.close()


def unenroll_user(user_id, course_id):
    """Remove an enrollment. Returns rowcount."""
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute(
            "DELETE FROM enrollments WHERE user_id = ? AND course_id = ?",
            (user_id, course_id)
        )
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()
