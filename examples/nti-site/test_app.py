import pytest
from flask import session, g
import models

def test_pages_opening(client):
    """Test opening all main site pages (landing, courses, login, register)."""
    # Landing page
    response = client.get("/")
    assert response.status_code == 200
    assert b"\xd9\x85\xd8\xb4\xd8\xb1\xd9\x88\xd8\xb9" in response.data or b"index" in response.data.lower()

    # Courses page
    response = client.get("/courses")
    assert response.status_code == 200

    # Login page
    response = client.get("/auth/login")
    assert response.status_code == 200

    # Register page
    response = client.get("/auth/register")
    assert response.status_code == 200


def test_registration_and_verification(client):
    """Test user registration and successful verification/login session."""
    # Get register page to obtain CSRF token in session
    client.get("/auth/register")
    
    with client.session_transaction() as sess:
        csrf_token = sess.get("csrf_token")

    # Post valid registration data
    response = client.post("/auth/register", data={
        "username": "testuser1",
        "email": "test1@example.com",
        "password": "Password123",
        "confirm_password": "Password123",
        "csrf_token": csrf_token
    }, follow_redirects=True)

    assert response.status_code == 200

    # Verify user is logged in
    with client.session_transaction() as sess:
        assert sess.get("user_id") is not None
        assert sess.get("username") == "testuser1"


def test_wrong_password_login(client):
    """Test login with wrong password is rejected."""
    # First register a user
    client.get("/auth/register")
    with client.session_transaction() as sess:
        csrf_token = sess.get("csrf_token")

    client.post("/auth/register", data={
        "username": "logintest",
        "email": "login@example.com",
        "password": "CorrectPassword123",
        "confirm_password": "CorrectPassword123",
        "csrf_token": csrf_token
    }, follow_redirects=True)

    # Logout
    with client.session_transaction() as sess:
        logout_csrf = sess.get("csrf_token")
    client.post("/auth/logout", data={"csrf_token": logout_csrf})

    # Try logging in with wrong password
    client.get("/auth/login")
    with client.session_transaction() as sess:
        login_csrf = sess.get("csrf_token")

    response = client.post("/auth/login", data={
        "email": "login@example.com",
        "password": "WrongPassword",
        "csrf_token": login_csrf
    })

    assert response.status_code in (200, 401)

    # Verify user is not logged in
    with client.session_transaction() as sess:
        assert sess.get("user_id") is None


def test_course_enrollment_duplicate_and_unenroll(client):
    """Test course enrollment, prevention of duplicates, and unenrollment."""
    # Register and login a user
    client.get("/auth/register")
    with client.session_transaction() as sess:
        csrf_token = sess.get("csrf_token")

    client.post("/auth/register", data={
        "username": "student1",
        "email": "student1@example.com",
        "password": "Password123",
        "confirm_password": "Password123",
        "csrf_token": csrf_token
    }, follow_redirects=True)

    with client.session_transaction() as sess:
        csrf_token = sess.get("csrf_token")

    # Get available courses to find a course ID
    courses = models.get_all_courses()
    assert len(courses) > 0
    course_id = courses[0]["id"]

    # Enroll in course
    response = client.post(f"/course/{course_id}/enroll", data={
        "csrf_token": csrf_token
    }, follow_redirects=True)
    assert response.status_code == 200

    # Try duplicate enrollment
    with client.session_transaction() as sess:
        csrf_token = sess.get("csrf_token")
    response = client.post(f"/course/{course_id}/enroll", data={
        "csrf_token": csrf_token
    }, follow_redirects=True)
    assert response.status_code == 200

    # Unenroll from course
    with client.session_transaction() as sess:
        csrf_token = sess.get("csrf_token")
    response = client.post(f"/course/{course_id}/unenroll", data={
        "csrf_token": csrf_token
    }, follow_redirects=True)
    assert response.status_code == 200


def test_csrf_protection_rejection(client):
    """Test that POST requests without a valid CSRF token are rejected."""
    # Register user
    client.get("/auth/register")
    with client.session_transaction() as sess:
        csrf_token = sess.get("csrf_token")

    client.post("/auth/register", data={
        "username": "csrftest",
        "email": "csrf@example.com",
        "password": "Password123",
        "confirm_password": "Password123",
        "csrf_token": csrf_token
    }, follow_redirects=True)

    courses = models.get_all_courses()
    course_id = courses[0]["id"]

    # Try enrolling with invalid or missing CSRF token
    response = client.post(f"/course/{course_id}/enroll", data={
        "csrf_token": "invalid_token_xyz"
    })

    assert response.status_code == 400
    with client.session_transaction() as sess:
        assert not models.is_enrolled(sess["user_id"], course_id)


def test_external_next_redirect_rejection(client):
    """Test external next parameter rejection and default redirection."""
    client.get("/auth/login")
    with client.session_transaction() as sess:
        csrf_token = sess.get("csrf_token")

    # Register/login user
    client.post("/auth/register", data={
        "username": "nexttest",
        "email": "next@example.com",
        "password": "Password123",
        "confirm_password": "Password123",
        "csrf_token": csrf_token
    }, follow_redirects=True)

    # Logout
    with client.session_transaction() as sess:
        logout_csrf = sess.get("csrf_token")
    client.post("/auth/logout", data={"csrf_token": logout_csrf})

    # Login with external malicious next URL
    client.get("/auth/login")
    with client.session_transaction() as sess:
        login_csrf = sess.get("csrf_token")

    response = client.post("/auth/login", data={
        "email": "next@example.com",
        "password": "Password123",
        "csrf_token": login_csrf,
        "next": "https://external-malicious-site.com"
    }, follow_redirects=False)

    # Should redirect to dashboard (default safe destination), not external site
    assert response.status_code == 302
    assert "https://external-malicious-site.com" not in response.headers.get("Location", "")
    assert "/dashboard" in response.headers.get("Location", "")


def test_api_users_returns_404(client):
    """Verify that /api/users returns 404 after API removal."""
    response = client.get("/api/users")
    assert response.status_code == 404

    response = client.post("/api/users", json={"username": "hacker"})
    assert response.status_code == 404


def test_footer_and_current_user(client):
    """Verify footer text presence and current_user context availability."""
    response = client.get("/")
    assert response.status_code == 200
    # Check footer required text (using utf-8 decoded check or substring check)
    footer_text = "مشروع تدريبي - ليس الموقع الرسمي للمعهد القومي للاتصالات".encode("utf-8")
    assert footer_text in response.data

    # Login and check current_user in dashboard / navbar
    client.get("/auth/register")
    with client.session_transaction() as sess:
        csrf_token = sess.get("csrf_token")

    client.post("/auth/register", data={
        "username": "footeruser",
        "email": "footer@example.com",
        "password": "Password123",
        "confirm_password": "Password123",
        "csrf_token": csrf_token
    }, follow_redirects=True)

    response = client.get("/dashboard")
    assert response.status_code == 200
    assert b"footeruser" in response.data


@pytest.mark.parametrize("target", ["//evil.com", "/\\evil.com", "/\t/evil.com", "/\n/evil.com", "javascript:alert(1)"])
def test_tricky_next_values_are_rejected(target):
    from app import is_safe_redirect_url
    assert not is_safe_redirect_url(target)
    assert is_safe_redirect_url("/course/1?")


def test_duplicate_enrollment_keeps_one_row(client):
    user_id = models.create_user("dup", "dup@example.com", "x")
    models.enroll_user(user_id, 1)
    with pytest.raises(ValueError):
        models.enroll_user(user_id, 1)
    assert len(models.get_enrollments_for_user(user_id)) == 1


def test_landing_marks_sample_courses(client):
    assert "بيانات تجريبية" in client.get("/").get_data(as_text=True)
