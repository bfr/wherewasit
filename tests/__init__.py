import os

# Tests never reach a real database: test_store sets its own local one.
os.environ.pop('DATABASE_URL', None)
