import os
import mysql.connector
from dotenv import load_dotenv

load_dotenv()


def run_sql_file(cursor, filepath):
    with open(filepath, 'r', encoding='utf-8') as sql_file:
        sql_commands = sql_file.read().split(';')
        for command in sql_commands:
            statement = command.strip()
            if statement:
                cursor.execute(statement)


def main():
    host = os.getenv('DB_HOST', 'localhost')
    port = int(os.getenv('DB_PORT', '3307'))
    user = os.getenv('DB_USER')
    password = os.getenv('DB_PASSWORD')
    db_name = os.getenv('DB_NAME', 'hospital_db')

    try:
        connection = mysql.connector.connect(host=host, port=port, user=user, password=password)
        connection.autocommit = True
        cursor = connection.cursor()
        cursor.execute(f"CREATE DATABASE IF NOT EXISTS {db_name}")
        cursor.execute(f"USE {db_name}")
        run_sql_file(cursor, os.path.join(os.path.dirname(__file__), 'database.sql'))
        print('Database initialization completed successfully.')
    except mysql.connector.Error as err:
        print('Database initialization failed:', err)
    except FileNotFoundError:
        print('database.sql not found. Please ensure the file exists.')
    finally:
        if 'cursor' in locals() and cursor is not None:
            cursor.close()
        if 'connection' in locals() and connection.is_connected():
            connection.close()


if __name__ == '__main__':
    main()
