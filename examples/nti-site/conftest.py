import os
import tempfile
import pytest
from app import app
import models

@pytest.fixture(scope="function")
def client():
    # Create a temporary file for the isolated test database
    db_fd, db_path = tempfile.mkstemp(suffix=".db")
    
    # Point models to the temporary database
    models.DATABASE = db_path
    
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False  # If Flask-WTF is used or custom CSRF
    
    with app.test_client() as client:
        with app.app_context():
            models.create_tables()
            from init_db import seed_test_data
            seed_test_data()
        yield client
        
    os.close(db_fd)
    try:
        os.unlink(db_path)
    except OSError:
        pass
