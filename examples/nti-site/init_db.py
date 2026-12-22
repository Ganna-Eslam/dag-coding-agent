"""Standalone script: create tables and insert test data idempotently."""
from models import create_tables, get_db

TEST_COURSES = [
    (
        "دورة بايثون للمبتدئين",
        "تعلم أساسيات برمجة بايثون من الصفر",
        "فريق التدريب",
        20,
        True,  # is_test_data -> بيانات تجريبية
    ),
    (
        "أساسيات قواعد البيانات",
        "تعلم تصميم واستعلام قواعد البيانات العلائقية",
        "فريق التدريب",
        15,
        True,
    ),
    (
        "تطوير الويب باستخدام فلاسك",
        "بناء تطبيقات ويب باستخدام إطار العمل فلاسك",
        "فريق التدريب",
        25,
        True,
    ),
    (
        "مدخل إلى أمن المعلومات",
        "مفاهيم أساسية في تأمين الأنظمة وحماية البيانات",
        "فريق التدريب",
        18,
        True,
    ),
]


def seed_test_data():
    """Insert the predefined test courses marked as بيانات تجريبية without duplicating if run multiple times."""
    conn = get_db()
    try:
        cur = conn.cursor()
        inserted_count = 0
        for title, description, instructor, duration_hours, is_test in TEST_COURSES:
            # Check if a course with this exact title already exists to prevent duplication
            cur.execute("SELECT id FROM courses WHERE title = ?", (title,))
            existing = cur.fetchone()
            if not existing:
                cur.execute(
                    "INSERT INTO courses (title, description, instructor, duration_hours, is_test_data) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (title, description, instructor, duration_hours, 1 if is_test else 0)
                )
                inserted_count += 1
        conn.commit()
        print(f"تم إدخال {inserted_count} دورة جديدة كبيانات تجريبية (تم تجنب التكرار مسبقاً).")
    finally:
        conn.close()


if __name__ == "__main__":
    create_tables()
    seed_test_data()
    print("تم إنشاء الجداول وإدخال البيانات التجريبية بنجاح في nti_courses.db")
