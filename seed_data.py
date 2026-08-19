import os
from dotenv import load_dotenv
import mysql.connector
from werkzeug.security import generate_password_hash

load_dotenv()


def get_connection():
    return mysql.connector.connect(
        host=os.getenv('DB_HOST', 'localhost'),
        port=int(os.getenv('DB_PORT', '3307')),
        user=os.getenv('DB_USER'),
        password=os.getenv('DB_PASSWORD'),
        database=os.getenv('DB_NAME', 'hospital_db'),
        autocommit=True,
    )


def insert_if_missing(cursor, table, unique_column, row):
    placeholders = ', '.join(['%s'] * len(row))
    columns = ', '.join(row.keys())
    cursor.execute(f"SELECT id FROM {table} WHERE {unique_column} = %s", (row[unique_column],))
    if cursor.fetchone() is None:
        cursor.execute(
            f"INSERT INTO {table} ({columns}) VALUES ({placeholders})",
            tuple(row.values()),
        )


def main():
    try:
        connection = get_connection()
        cursor = connection.cursor()

        admins = [
            {
                'username': 'admin@gmail.com',
                'password': generate_password_hash('admin123'),
                'name': 'Admin Olivia',
                'email': 'admin@citycare.com',
            }
        ]

        doctors = [
            {
                'name': 'Dr. Neha Rao',
                'specialization': 'Cardiology',
                'qualification': 'MBBS, MD',
                'department': 'Cardiology',
                'contact': '9876543210',
                'email': 'neha@citycare.com',
                'username': 'doctor@gmail.com',
                'password': generate_password_hash('doctor123'),
            },
            {
                'name': 'Dr. Karan Singh',
                'specialization': 'Orthopedics',
                'qualification': 'MBBS, MS',
                'department': 'Orthopedics',
                'contact': '9800123456',
                'email': 'karan@citycare.com',
                'username': 'doctor2@gmail.com',
                'password': generate_password_hash('doctor123'),
            },
        ]

        nurses = [
            {
                'name': 'Nurse Priya',
                'contact': '9812345678',
                'email': 'priya@citycare.com',
                'username': 'nurse@gmail.com',
                'password': generate_password_hash('nurse123'),
                'ward': 'ICU',
                'shift': 'Night',
            }
        ]

        patients = [
            {
                'name': 'Riya Sharma',
                'age': 32,
                'gender': 'Female',
                'blood_group': 'A+',
                'contact': '9876543210',
                'address': '24 Blue River Lane, CityCare',
                'username': 'patient@gmail.com',
                'password': generate_password_hash('patient123'),
                'email': 'riya@citycare.com',
                'condition': 'General Checkup',
            },
            {
                'name': 'Arun Mehta',
                'age': 45,
                'gender': 'Male',
                'blood_group': 'B+',
                'contact': '9812345670',
                'address': '13 Sunrise Apartments, CityCare',
                'username': 'patient2@gmail.com',
                'password': generate_password_hash('patient123'),
                'email': 'arun@citycare.com',
                'condition': 'Diabetes Care',
            },
        ]

        for admin in admins:
            insert_if_missing(cursor, 'admins', 'username', admin)

        for doctor in doctors:
            insert_if_missing(cursor, 'doctors', 'username', doctor)

        for nurse in nurses:
            insert_if_missing(cursor, 'nurses', 'username', nurse)

        for patient in patients:
            insert_if_missing(cursor, 'patients', 'username', patient)

        cursor.execute("SELECT id FROM patients WHERE username = %s", ('patient@gmail.com',))
        riya_id = cursor.fetchone()[0]
        cursor.execute("SELECT id FROM patients WHERE username = %s", ('patient2@gmail.com',))
        arun_id = cursor.fetchone()[0]
        cursor.execute("SELECT id FROM doctors WHERE username = %s", ('doctor@gmail.com',))
        neha_id = cursor.fetchone()[0]
        cursor.execute("SELECT id FROM doctors WHERE username = %s", ('doctor2@gmail.com',))
        karan_id = cursor.fetchone()[0]

        appointments = [
            {
                'patient_id': riya_id,
                'doctor_id': neha_id,
                'doctor_name': 'Dr. Neha Rao',
                'appointment_date': None,
                'appointment_time': '09:30 AM',
                'status': 'Confirmed',
            },
            {
                'patient_id': arun_id,
                'doctor_id': karan_id,
                'doctor_name': 'Dr. Karan Singh',
                'appointment_date': None,
                'appointment_time': '11:00 AM',
                'status': 'Pending',
            },
        ]

        for appointment in appointments:
            cursor.execute(
                "SELECT id FROM appointments WHERE patient_id = %s AND doctor_id = %s AND appointment_time = %s",
                (appointment['patient_id'], appointment['doctor_id'], appointment['appointment_time']),
            )
            if cursor.fetchone() is None:
                cursor.execute(
                    "INSERT INTO appointments (patient_id, doctor_id, doctor_name, appointment_date, appointment_time, status) VALUES (%s, %s, %s, %s, %s, %s)",
                    (
                        appointment['patient_id'],
                        appointment['doctor_id'],
                        appointment['doctor_name'],
                        appointment['appointment_date'],
                        appointment['appointment_time'],
                        appointment['status'],
                    ),
                )

        medical_records = [
            {
                'patient_id': riya_id,
                'patient_name': 'Riya Sharma',
                'gender': 'Female',
                'blood_group': 'A+',
                'dob': '1992-05-10',
                'contact': '9876543210',
                'height_cm': 165.0,
                'weight_kg': 62.0,
                'allergies': 'Peanuts',
                'chronic_diseases': 'Hypertension',
                'medical_history': 'Appendectomy 2018',
                'surgeries': 'Appendectomy',
            }
        ]

        for record in medical_records:
            cursor.execute(
                "SELECT id FROM medical_records WHERE patient_id = %s AND created_date = %s",
                (record['patient_id'], record['dob']),
            )
            if cursor.fetchone() is None:
                cursor.execute(
                    "INSERT INTO medical_records (patient_id, patient_name, gender, blood_group, dob, contact, height_cm, weight_kg, allergies, chronic_diseases, medical_history, surgeries) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        record['patient_id'],
                        record['patient_name'],
                        record['gender'],
                        record['blood_group'],
                        record['dob'],
                        record['contact'],
                        record['height_cm'],
                        record['weight_kg'],
                        record['allergies'],
                        record['chronic_diseases'],
                        record['medical_history'],
                        record['surgeries'],
                    ),
                )

        billing_entries = [
            {
                'patient_id': riya_id,
                'consultation': 500.00,
                'lab': 1500.00,
                'pharmacy': 300.00,
                'status': 'Paid',
            },
            {
                'patient_id': arun_id,
                'consultation': 650.00,
                'lab': 1200.00,
                'pharmacy': 450.00,
                'status': 'Pending',
            },
        ]

        for bill in billing_entries:
            cursor.execute(
                "SELECT id FROM billing WHERE patient_id = %s AND consultation = %s AND lab = %s AND pharmacy = %s",
                (bill['patient_id'], bill['consultation'], bill['lab'], bill['pharmacy']),
            )
            if cursor.fetchone() is None:
                cursor.execute(
                    "INSERT INTO billing (patient_id, consultation, lab, pharmacy, status) VALUES (%s, %s, %s, %s, %s)",
                    (bill['patient_id'], bill['consultation'], bill['lab'], bill['pharmacy'], bill['status']),
                )

        cursor.execute("SELECT id FROM billing WHERE patient_id = %s AND status = 'Paid' LIMIT 1", (riya_id,))
        paid_bill_id = cursor.fetchone()[0]
        cursor.execute("SELECT id FROM billing WHERE patient_id = %s AND status = 'Pending' LIMIT 1", (arun_id,))
        pending_bill_id = cursor.fetchone()[0]

        payments = [
            {
                'billing_id': paid_bill_id,
                'amount': 2300.00,
                'payment_method': 'Credit Card',
                'status': 'Completed',
            }
        ]

        for payment in payments:
            cursor.execute(
                "SELECT id FROM payments WHERE billing_id = %s AND amount = %s",
                (payment['billing_id'], payment['amount']),
            )
            if cursor.fetchone() is None:
                cursor.execute(
                    "INSERT INTO payments (billing_id, amount, payment_method, status) VALUES (%s, %s, %s, %s)",
                    (payment['billing_id'], payment['amount'], payment['payment_method'], payment['status']),
                )

        connection.commit()
        print('Sample data seeded successfully.')
    except mysql.connector.Error as err:
        print('Failed to seed sample data:', err)
    finally:
        if 'cursor' in locals() and cursor is not None:
            cursor.close()
        if 'connection' in locals() and connection.is_connected():
            connection.close()


if __name__ == '__main__':
    main()
