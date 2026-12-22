import os
import re
import secrets
import hmac
from functools import wraps
from flask import (
    Flask, request, Blueprint, render_template, render_template_string,
    redirect, url_for, session, flash, g
)
import jinja2
from werkzeug.security import generate_password_hash, check_password_hash

from models import (
    create_tables,
    get_db,
    create_user,
    get_user_by_id,
    get_user_by_username,
    get_user_by_email,
    get_all_courses,
    get_course_by_id,
    enroll_user,
    unenroll_user,
    is_enrolled,
    get_enrollments_for_user,
)

app = Flask(__name__)
# 2. Secret key from environment or secrets.token_hex(32)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)


# ------------------------------------------------------------------
# Template helper: render template or fallback string if not found
# ------------------------------------------------------------------
def render_or_fallback(template_name, fallback_string, **context):
    """Render a template file if it exists, otherwise render the fallback Jinja string."""
    try:
        return render_template(template_name, **context)
    except jinja2.exceptions.TemplateNotFound:
        return render_template_string(fallback_string, **context)


# ------------------------------------------------------------------
# CSRF and Session Protection Helpers
# ------------------------------------------------------------------
class CSRFTokenStr(str):
    """String subclass that is also callable, so {{ csrf_token }} and {{ csrf_token() }} both work."""
    def __call__(self):
        return str(self)


def generate_csrf_token():
    """Generate a CSRF token and store it in the session if not present."""
    if 'csrf_token' not in session:
        session['csrf_token'] = secrets.token_hex(32)
    return session['csrf_token']


def get_request_csrf_token():
    """Extract CSRF token from form, JSON body, or request headers."""
    token = request.form.get("csrf_token")
    if not token and request.is_json:
        token = (request.get_json(silent=True) or {}).get("csrf_token")
    if not token:
        token = request.headers.get("X-CSRFToken") or request.headers.get("X-CSRF-Token")
    return token


def validate_csrf_token(token):
    """Validate CSRF token against the token in the session."""
    session_token = session.get('csrf_token')
    if not token or not session_token:
        return False
    return hmac.compare_digest(str(token), str(session_token))


def regenerate_session(user_id, username):
    """Regenerate session to prevent fixation and set new CSRF token."""
    session.clear()
    session['csrf_token'] = secrets.token_hex(32)
    session['user_id'] = user_id
    session['username'] = username


# ------------------------------------------------------------------
# 3. Safe internal redirect validator
# ------------------------------------------------------------------
def is_safe_redirect_url(target):
    """
    Accept internal path starting with / only.
    Must not start with // and must not contain \\.
    """
    if not target or not isinstance(target, str):
        return False
    if not target.startswith('/'):
        return False
    if target.startswith('//'):
        return False
    if '\\' in target:
        return False
    # Browsers and Werkzeug drop tabs and newlines, so "/<tab>/evil.com" would become "//evil.com".
    if any(ord(ch) <= 32 or ord(ch) == 127 for ch in target):
        return False
    return True


# ------------------------------------------------------------------
# Authentication decorator
# ------------------------------------------------------------------
def login_required(f):
    """Protect routes requiring authentication; sends request.full_path in next."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('auth.login', next=request.full_path))
        return f(*args, **kwargs)
    return decorated_function


# ------------------------------------------------------------------
# Context processors & Request hooks
# ------------------------------------------------------------------
@app.before_request
def load_current_user():
    """Load current authenticated user into g.current_user."""
    user_id = session.get('user_id')
    if user_id:
        user = get_user_by_id(user_id)
        if user:
            g.current_user = user
        else:
            session.pop('user_id', None)
            g.current_user = None
    else:
        g.current_user = None


@app.context_processor
def inject_globals():
    """4. Make csrf_token and current_user available in all templates."""
    token = generate_csrf_token()
    return dict(
        current_user=g.current_user,
        csrf_token=CSRFTokenStr(token)
    )


# ------------------------------------------------------------------
# 6. Database auto-initialisation & seeding on startup
# ------------------------------------------------------------------
def init_db_and_seed():
    """Create tables and insert test courses if the courses table is empty."""
    create_tables()
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM courses")
        row = cur.fetchone()
        count = row[0] if row else 0
        if count == 0:
            from init_db import seed_test_data
            seed_test_data()
    finally:
        conn.close()


# Run DB initialization and seeding on app startup
init_db_and_seed()


# ------------------------------------------------------------------
# Authentication Blueprint (/auth)
# ------------------------------------------------------------------
auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Register a new user."""
    if request.method == "GET":
        if 'user_id' in session and g.current_user:
            return redirect(url_for('dashboard'))
        return render_template("auth/register.html")

    # CSRF check
    csrf_token = get_request_csrf_token()
    if not validate_csrf_token(csrf_token):
        flash("رمز التحقق غير صالح. يرجى المحاولة مرة أخرى.", "error")
        return render_template("auth/register.html"), 400

    username = request.form.get("username", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    confirm_password = request.form.get("confirm_password", "")

    # Input validation
    errors = []
    if not username:
        errors.append("اسم المستخدم مطلوب")
    elif len(username) < 3 or len(username) > 30:
        errors.append("اسم المستخدم يجب أن يكون بين 3 و 30 حرفاً")
    elif not re.match(r"^[a-zA-Z0-9_]+$", username):
        errors.append("اسم المستخدم يجب أن يحتوي على حروف وأرقام وشرطة سفلية فقط")

    if not email:
        errors.append("البريد الإلكتروني مطلوب")
    elif "@" not in email or "." not in email:
        errors.append("صيغة البريد الإلكتروني غير صحيحة")

    if not password:
        errors.append("كلمة المرور مطلوبة")
    elif len(password) < 8:
        errors.append("كلمة المرور يجب أن تكون 8 أحرف على الأقل")

    if password != confirm_password:
        errors.append("كلمة المرور وتأكيدها غير متطابقين")

    # Check for existing user without revealing exceptions
    if not errors:
        if get_user_by_username(username):
            errors.append("اسم المستخدم مستخدم بالفعل")
        if get_user_by_email(email):
            errors.append("البريد الإلكتروني مسجل بالفعل")

    if errors:
        for err in errors:
            flash(err, "error")
        return render_template("auth/register.html"), 400

    # Create user
    password_hash = generate_password_hash(password)
    try:
        user_id = create_user(username=username, email=email, password_hash=password_hash)
        regenerate_session(user_id, username)
        flash("تم التسجيل بنجاح! مرحباً بك.", "success")
        return redirect(url_for('dashboard'))
    except Exception:
        flash("حدث خطأ أثناء إنشاء الحساب. يرجى المحاولة مرة أخرى.", "error")
        return render_template("auth/register.html"), 400


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Log in an existing user."""
    if request.method == "GET":
        if 'user_id' in session and g.current_user:
            return redirect(url_for('dashboard'))
        return render_template("auth/login.html")

    # CSRF check
    csrf_token = get_request_csrf_token()
    if not validate_csrf_token(csrf_token):
        flash("رمز التحقق غير صالح. يرجى المحاولة مرة أخرى.", "error")
        return render_template("auth/login.html"), 400

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    # Always use generic error (never reveal whether email exists)
    if not email or not password:
        flash("بيانات الدخول غير صحيحة", "error")
        return render_template("auth/login.html"), 401

    user = get_user_by_email(email)
    if not user or not check_password_hash(user['password_hash'], password):
        flash("بيانات الدخول غير صحيحة", "error")
        return render_template("auth/login.html"), 401

    # Login successful - regenerate session
    regenerate_session(user['id'], user['username'])
    flash("تم تسجيل الدخول بنجاح", "success")

    # Validate next redirect
    next_url = request.form.get("next") or request.args.get("next")
    if not is_safe_redirect_url(next_url) or next_url.startswith('/auth/login') or next_url.startswith('/login'):
        next_url = url_for('dashboard')

    return redirect(next_url)


@auth_bp.route("/logout", methods=["POST"])
def logout():
    """4. Log out the current user via POST with CSRF verification."""
    csrf_token = get_request_csrf_token()
    if not validate_csrf_token(csrf_token):
        flash("رمز التحقق غير صالح. يرجى المحاولة مرة أخرى.", "error")
        return ("رمز التحقق غير صالح", 400)

    session.clear()
    flash("تم تسجيل الخروج بنجاح", "success")
    return redirect(url_for('index'))


app.register_blueprint(auth_bp)

# Top-level route aliases matching base.html endpoint names
app.add_url_rule("/auth/login", endpoint="login", view_func=login, methods=["GET", "POST"])
app.add_url_rule("/login", endpoint="login_short", view_func=login, methods=["GET", "POST"])

app.add_url_rule("/auth/register", endpoint="register", view_func=register, methods=["GET", "POST"])
app.add_url_rule("/register", endpoint="register_short", view_func=register, methods=["GET", "POST"])

app.add_url_rule("/auth/logout", endpoint="logout", view_func=logout, methods=["POST"])
app.add_url_rule("/logout", endpoint="logout_short", view_func=logout, methods=["POST"])


# ------------------------------------------------------------------
# Public and Protected Site Routes
# ------------------------------------------------------------------
@app.route("/", endpoint="index")
def index():
    """Landing page."""
    all_courses = get_all_courses()
    return render_or_fallback(
        "landing.html",
        """{% extends "base.html" %}
        {% block title %}الرئيسية - منصة الكورسات{% endblock %}
        {% block content %}
        <div class="container" style="padding: 2rem 1rem;">
            <div style="text-align: center; padding: 3rem 1rem; background: var(--surface); border-radius: var(--radius); border: 1px solid var(--border); margin-bottom: 2.5rem; box-shadow: var(--shadow);">
                <h1 style="font-size: 2.2rem; color: var(--primary); margin-bottom: 1rem;">مرحباً بكم في منصة الكورسات التدريبية</h1>
                <p style="font-size: 1.15rem; color: var(--text-muted); max-width: 600px; margin: 0 auto 1.5rem; line-height: 1.8;">
                    مشروع تدريبي يقدم مسارات تعليمية تقنية متميزة في البرمجة وقواعد البيانات وأمن المعلومات.
                </p>
                {% if not current_user %}
                    <div style="display: flex; gap: 1rem; justify-content: center; flex-wrap: wrap;">
                        <a href="{{ url_for('auth.register') }}" class="btn btn-primary">ابدأ الآن مجاناً</a>
                        <a href="{{ url_for('courses') }}" class="btn btn-secondary">تصفح الكورسات</a>
                    </div>
                {% else %}
                    <a href="{{ url_for('dashboard') }}" class="btn btn-primary">الانتقال إلى لوحة التحكم</a>
                {% endif %}
            </div>

            <h2 style="margin-bottom: 1.5rem; color: var(--text);">أحدث الكورسات التدريبية</h2>
            {% if courses %}
                <div class="courses-grid">
                    {% for c in courses %}
                        <div class="course-card">
                            <div class="card-body">
                                <h3>{{ c.title }}</h3>
                                <p>{{ c.description or 'لا يوجد وصف متاح.' }}</p>
                            </div>
                            <div class="card-footer">
                                <span class="price">{{ c.duration_hours }} ساعة</span>
                                <a href="{{ url_for('course_detail', course_id=c.id) }}" class="btn btn-primary" style="padding: 0.4rem 0.8rem; font-size: 0.9rem;">التفاصيل والتسجيل</a>
                            </div>
                        </div>
                    {% endfor %}
                </div>
            {% else %}
                <p style="text-align: center; color: var(--text-muted);">لا توجد دورات حالياً.</p>
            {% endif %}
        </div>
        {% endblock %}""",
        courses=all_courses,
    )


@app.route("/courses", endpoint="courses")
def courses():
    """Courses catalog page."""
    all_courses = get_all_courses()
    return render_or_fallback(
        "courses.html",
        """{% extends "base.html" %}
        {% block title %}الكورسات المتاحة - منصة الكورسات{% endblock %}
        {% block content %}
        <div class="container" style="padding: 2rem 1rem;">
            <h1 style="margin-bottom: 0.5rem; text-align: center;">جميع الدورات التدريبية</h1>
            <p style="text-align: center; color: var(--text-muted); margin-bottom: 2rem;">تصفح الكورسات المتاحة وسجل لتطوير مهاراتك</p>
            {% if courses %}
                <div class="courses-grid">
                    {% for c in courses %}
                        <div class="course-card">
                            <div class="card-body">
                                <h3>{{ c.title }}</h3>
                                <p>{{ c.description or 'لا يوجد وصف متاح.' }}</p>
                            </div>
                            <div class="card-footer">
                                <span class="price">{{ c.duration_hours }} ساعة</span>
                                <a href="{{ url_for('course_detail', course_id=c.id) }}" class="btn btn-primary" style="padding: 0.4rem 0.8rem; font-size: 0.9rem;">عرض التفاصيل</a>
                            </div>
                        </div>
                    {% endfor %}
                </div>
            {% else %}
                <p style="text-align: center; color: var(--text-muted); margin-top: 2rem;">لا توجد كورسات متاحة حالياً.</p>
            {% endif %}
        </div>
        {% endblock %}""",
        courses=all_courses,
    )


@app.route("/course/<int:course_id>", endpoint="course_detail")
@app.route("/courses/<int:course_id>", endpoint="course_detail_alias")
def course_detail(course_id):
    """Course detail page."""
    course = get_course_by_id(course_id)
    if not course:
        flash("الدورة التدريبية غير موجودة.", "error")
        return render_or_fallback(
            "404.html",
            """{% extends "base.html" %}
            {% block title %}الدورة غير موجودة{% endblock %}
            {% block content %}
            <div class="container" style="text-align: center; padding: 3rem 1rem;">
                <h2>الدورة التدريبية غير موجودة</h2>
                <p>عذراً، الدورة التي تبحث عنها غير متوفرة أو قد تم حذفها.</p>
                <a href="{{ url_for('courses') }}" class="btn btn-primary" style="margin-top: 1rem;">عرض جميع الكورسات</a>
            </div>
            {% endblock %}"""
        ), 404

    user_enrolled = False
    if session.get('user_id'):
        user_enrolled = is_enrolled(session['user_id'], course_id)

    return render_or_fallback(
        "course_detail.html",
        """{% extends "base.html" %}
        {% block title %}{{ course.title }} - منصة الكورسات{% endblock %}
        {% block content %}
        <div class="container" style="max-width: 800px; margin: 2rem auto; padding: 0 1rem;">
            <div class="course-card" style="padding: 2rem;">
                <h1 style="margin-bottom: 1rem; color: var(--text);">{{ course.title }}</h1>
                <p style="font-size: 1.1rem; color: var(--text-muted); margin-bottom: 1.5rem; line-height: 1.8;">
                    {{ course.description or 'لا يوجد وصف متاح لهذه الدورة حالياً.' }}
                </p>
                <div style="background: var(--bg); padding: 1rem; border-radius: var(--radius); margin-bottom: 1.5rem;">
                    <p style="margin-bottom: 0.5rem;"><strong>المدرب:</strong> {{ course.instructor or 'غير محدد' }}</p>
                    <p style="margin-bottom: 0;"><strong>المدة:</strong> {{ course.duration_hours }} ساعة تدريبية</p>
                </div>
                <div style="display: flex; gap: 1rem; align-items: center; flex-wrap: wrap;">
                    {% if current_user %}
                        {% if user_enrolled %}
                            <span class="alert alert-success" style="display: inline-block; margin: 0; padding: 0.5rem 1rem;">أنت مسجل في هذه الدورة</span>
                            <form method="POST" action="{{ url_for('unenroll_course', course_id=course.id) }}" style="display: inline;">
                                <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
                                <button type="submit" class="btn btn-secondary" onclick="return confirm('هل أنت متأكد من رغبتك في إلغاء التسجيل؟')">إلغاء التسجيل</button>
                            </form>
                        {% else %}
                            <form method="POST" action="{{ url_for('enroll_course', course_id=course.id) }}" style="display: inline;">
                                <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
                                <button type="submit" class="btn btn-primary">التسجيل في هذه الدورة</button>
                            </form>
                        {% endif %}
                    {% else %}
                        <a href="{{ url_for('auth.login', next=request.full_path) }}" class="btn btn-primary">سجل دخولك للالتحاق بالدورة</a>
                    {% endif %}
                    <a href="{{ url_for('courses') }}" class="btn btn-secondary">العودة لقائمة الكورسات</a>
                </div>
            </div>
        </div>
        {% endblock %}""",
        course=course,
        enrolled=user_enrolled,
        user_enrolled=user_enrolled,
    )


# ------------------------------------------------------------------
# Course Enrollment & Unenrollment (Protected, POST with CSRF)
# ------------------------------------------------------------------
@app.route("/course/<int:course_id>/enroll", methods=["POST"], endpoint="enroll_course")
@app.route("/courses/<int:course_id>/enroll", methods=["POST"], endpoint="enroll_course_alias")
@app.route("/enroll/<int:course_id>", methods=["POST"], endpoint="enroll_short")
@login_required
def enroll(course_id):
    """Enroll the current user in a course."""
    csrf_token = get_request_csrf_token()
    if not validate_csrf_token(csrf_token):
        flash("رمز التحقق غير صالح. يرجى المحاولة مرة أخرى.", "error")
        return redirect(url_for('course_detail', course_id=course_id)), 400

    course = get_course_by_id(course_id)
    if not course:
        flash("الدورة التدريبية غير موجودة.", "error")
        return redirect(url_for('courses')), 404

    user_id = session['user_id']
    if is_enrolled(user_id, course_id):
        flash("أنت مسجل بالفعل في هذه الدورة.", "info")
        return redirect(url_for('dashboard'))

    try:
        enroll_user(user_id, course_id)
        flash("تم التسجيل في الدورة بنجاح.", "success")
    except Exception:
        flash("حدث خطأ أثناء التسجيل في الدورة. يرجى المحاولة مرة أخرى.", "error")
        return redirect(url_for('course_detail', course_id=course_id)), 400

    return redirect(url_for('dashboard'))


@app.route("/enroll", methods=["POST"], endpoint="enroll")
@login_required
def enroll_form():
    """Enroll via form POST with course_id."""
    csrf_token = get_request_csrf_token()
    if not validate_csrf_token(csrf_token):
        flash("رمز التحقق غير صالح. يرجى المحاولة مرة أخرى.", "error")
        return redirect(url_for('courses')), 400

    course_id = request.form.get("course_id", type=int)
    if not course_id:
        flash("معرف الدورة غير صالح.", "error")
        return redirect(url_for('courses')), 400

    return enroll(course_id)


@app.route("/course/<int:course_id>/unenroll", methods=["POST"], endpoint="unenroll_course")
@app.route("/courses/<int:course_id>/unenroll", methods=["POST"], endpoint="unenroll_course_alias")
@app.route("/unenroll/<int:course_id>", methods=["POST"], endpoint="unenroll_short")
@app.route("/course/<int:course_id>/cancel", methods=["POST"], endpoint="cancel_course")
@login_required
def unenroll(course_id):
    """Unenroll the current user from a course."""
    csrf_token = get_request_csrf_token()
    if not validate_csrf_token(csrf_token):
        flash("رمز التحقق غير صالح. يرجى المحاولة مرة أخرى.", "error")
        return redirect(url_for('dashboard')), 400

    course = get_course_by_id(course_id)
    if not course:
        flash("الدورة التدريبية غير موجودة.", "error")
        return redirect(url_for('dashboard')), 404

    user_id = session['user_id']
    try:
        deleted = unenroll_user(user_id, course_id)
        if deleted:
            flash("تم إلغاء التسجيل في الدورة بنجاح.", "success")
        else:
            flash("أنت لست مسجلاً في هذه الدورة.", "info")
    except Exception:
        flash("حدث خطأ أثناء إلغاء التسجيل في الدورة. يرجى المحاولة مرة أخرى.", "error")
        return redirect(url_for('dashboard')), 400

    return redirect(url_for('dashboard'))


@app.route("/unenroll", methods=["POST"], endpoint="unenroll")
@app.route("/cancel", methods=["POST"], endpoint="cancel")
@login_required
def unenroll_form():
    """Unenroll via form POST with course_id."""
    csrf_token = get_request_csrf_token()
    if not validate_csrf_token(csrf_token):
        flash("رمز التحقق غير صالح. يرجى المحاولة مرة أخرى.", "error")
        return redirect(url_for('dashboard')), 400

    course_id = request.form.get("course_id", type=int)
    if not course_id:
        flash("معرف الدورة غير صالح.", "error")
        return redirect(url_for('dashboard')), 400

    return unenroll(course_id)


# ------------------------------------------------------------------
# User Dashboard (Protected)
# ------------------------------------------------------------------
@app.route("/dashboard", endpoint="dashboard")
@login_required
def dashboard():
    """User dashboard showing enrolled courses."""
    user_id = session['user_id']
    enrollments = get_enrollments_for_user(user_id)
    return render_or_fallback(
        "dashboard.html",
        """{% extends "base.html" %}
        {% block title %}لوحة التحكم - منصة الكورسات{% endblock %}
        {% block content %}
        <div class="container" style="padding: 2rem 1rem;">
            <div style="margin-bottom: 2rem;">
                <h1 style="color: var(--text); margin-bottom: 0.5rem;">لوحة التحكم</h1>
                <p style="color: var(--text-muted);">أهلاً بك يا {{ current_user.username if current_user else '' }}، إليك الكورسات المسجل بها:</p>
            </div>

            {% if enrollments %}
                <div class="courses-grid">
                    {% for e in enrollments %}
                        <div class="course-card">
                            <div class="card-body">
                                <h3>{{ e.course_title }}</h3>
                                <p>المدة التدريبية: {{ e.duration_hours }} ساعة</p>
                                <p style="font-size: 0.8rem; color: var(--text-muted); margin-top: 0.5rem;">تاريخ التسجيل: {{ e.enrolled_at[:10] }}</p>
                            </div>
                            <div class="card-footer" style="gap: 0.5rem;">
                                <a href="{{ url_for('course_detail', course_id=e.course_id) }}" class="btn btn-primary" style="padding: 0.4rem 0.8rem; font-size: 0.85rem;">عرض الكورس</a>
                                <form method="POST" action="{{ url_for('unenroll_course', course_id=e.course_id) }}" style="display: inline; margin: 0;">
                                    <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
                                    <button type="submit" class="btn btn-secondary" style="padding: 0.4rem 0.8rem; font-size: 0.85rem;" onclick="return confirm('هل تريد إلغاء التسجيل في هذه الدورة؟')">إلغاء التسجيل</button>
                                </form>
                            </div>
                        </div>
                    {% endfor %}
                </div>
            {% else %}
                <div style="text-align: center; padding: 3rem 1rem; background: var(--surface); border-radius: var(--radius); border: 1px solid var(--border);">
                    <h3 style="margin-bottom: 0.5rem; color: var(--text);">لم تسجل في أي كورس بعد</h3>
                    <p style="color: var(--text-muted); margin-bottom: 1.5rem;">تصفح الكورسات المتاحة واختر ما يناسبك لبدء رحلتك التعليمية.</p>
                    <a href="{{ url_for('courses') }}" class="btn btn-primary">استعراض الكورسات</a>
                </div>
            {% endif %}
        </div>
        {% endblock %}""",
        enrollments=enrollments,
    )


# ------------------------------------------------------------------
# CLI and Error Handlers
# ------------------------------------------------------------------
@app.cli.command("init-db")
def init_db_command():
    """CLI command to initialise database tables and seed test data."""
    init_db_and_seed()
    print("Database initialised and seeded.")


@app.errorhandler(400)
def bad_request(e):
    return render_or_fallback(
        "400.html",
        """{% extends "base.html" %}
        {% block title %}طلب غير صالح{% endblock %}
        {% block content %}
        <div class="container text-center" style="padding: 2rem; text-align: center;">
            <h2>400 - طلب غير صالح</h2>
            <p>تعذر معالجة الطلب، يرجى المحاولة مرة أخرى.</p>
            <a href="{{ url_for('index') }}" class="btn btn-primary" style="margin-top: 1rem;">العودة للرئيسية</a>
        </div>
        {% endblock %}""",
    ), 400


@app.errorhandler(403)
def forbidden(e):
    return render_or_fallback(
        "403.html",
        """{% extends "base.html" %}
        {% block title %}غير مصرح{% endblock %}
        {% block content %}
        <div class="container text-center" style="padding: 2rem; text-align: center;">
            <h2>403 - وصول غير مصرح</h2>
            <p>ليس لديك الصلاحية للوصول إلى هذه الصفحة.</p>
            <a href="{{ url_for('index') }}" class="btn btn-primary" style="margin-top: 1rem;">العودة للرئيسية</a>
        </div>
        {% endblock %}""",
    ), 403


@app.errorhandler(404)
def page_not_found(e):
    return render_or_fallback(
        "404.html",
        """{% extends "base.html" %}
        {% block title %}الصفحة غير موجودة{% endblock %}
        {% block content %}
        <div class="container text-center" style="padding: 2rem; text-align: center;">
            <h2>404 - الصفحة غير موجودة</h2>
            <p>عذراً، الصفحة التي تبحث عنها غير موجودة.</p>
            <a href="{{ url_for('index') }}" class="btn btn-primary" style="margin-top: 1rem;">العودة للرئيسية</a>
        </div>
        {% endblock %}""",
    ), 404


@app.errorhandler(405)
def method_not_allowed(e):
    return render_or_fallback(
        "405.html",
        """{% extends "base.html" %}
        {% block title %}طريقة الطلب غير مسموح بها{% endblock %}
        {% block content %}
        <div class="container text-center" style="padding: 2rem; text-align: center;">
            <h2>405 - طريقة الطلب غير مسموح بها</h2>
            <p>لا يمكن تنفيذ هذه العملية بهذه الطريقة.</p>
            <a href="{{ url_for('index') }}" class="btn btn-primary" style="margin-top: 1rem;">العودة للرئيسية</a>
        </div>
        {% endblock %}""",
    ), 405


@app.errorhandler(500)
def internal_server_error(e):
    return render_or_fallback(
        "500.html",
        """{% extends "base.html" %}
        {% block title %}خطأ في الخادم{% endblock %}
        {% block content %}
        <div class="container text-center" style="padding: 2rem; text-align: center;">
            <h2>500 - حدث خطأ في الخادم</h2>
            <p>نعتذر عن هذا الخطأ، يرجى المحاولة مرة أخرى لاحقاً.</p>
            <a href="{{ url_for('index') }}" class="btn btn-primary" style="margin-top: 1rem;">العودة للرئيسية</a>
        </div>
        {% endblock %}""",
    ), 500


if __name__ == "__main__":
    init_db_and_seed()
    app.run(host="127.0.0.1", port=5000, debug=False)
