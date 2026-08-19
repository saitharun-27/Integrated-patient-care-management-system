import os
from dotenv import load_dotenv

try:
    import mysql.connector
except ImportError:
    mysql = None
else:
    mysql = mysql.connector

load_dotenv()


def get_db_connection():
    if mysql is None:
        return None

    try:
        connection = mysql.connect(
            host=os.getenv("DB_HOST", "localhost"),
            port=int(os.getenv("DB_PORT", "3307")),
            user=os.getenv("DB_USER"),
            password=os.getenv("DB_PASSWORD"),
            database=os.getenv("DB_NAME", "hospital_db"),
            autocommit=True,
        )
        return connection
    except mysql.Error:
        return None


def close_db_resources(connection=None, cursor=None):
    if cursor is not None:
        try:
            cursor.close()
        except Exception:
            pass
    if connection is not None and hasattr(connection, 'is_connected') and connection.is_connected():
        try:
            connection.close()
        except Exception:
            pass
