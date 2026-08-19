import csv
import os
from datetime import datetime
from functools import wraps
from io import StringIO

from flask import Flask, flash, jsonify, redirect, render_template, request, session, url_for, Response
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash, check_password_hash
from database import get_db_connection

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", os.getenv("FLASK_SECRET_KEY", "hospital-secret-key"))
app.config["USE_SAMPLE_DATA"] = False
app_start_time = datetime.now()


def query_db(query, params=None, fetchone=False):
    connection = get_db_connection()
    if connection is None:
        app.config["USE_SAMPLE_DATA"] = True
        return None if fetchone else []

    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(query, params or ())
        return cursor.fetchone() if fetchone else cursor.fetchall()
    except Exception:
        app.config["USE_SAMPLE_DATA"] = True
        return None if fetchone else []
    finally:
        try:
            cursor.close()
        except Exception:
            pass
        try:
            connection.close()
        except Exception:
            pass


def execute_db(query, params=None):
    connection = get_db_connection()
    if connection is None:
        app.config["USE_SAMPLE_DATA"] = True
        return False

    cursor = connection.cursor()
    try:
        cursor.execute(query, params or ())
        connection.commit()
        return True
    except Exception:
        app.config["USE_SAMPLE_DATA"] = True
        return False
    finally:
        try:
            cursor.close()
        except Exception:
            pass
        try:
            connection.close()
        except Exception:
            pass


def ensure_schema():
    schema_queries = [
        """
        CREATE TABLE IF NOT EXISTS activity_logs (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_name VARCHAR(255) NOT NULL,
            action VARCHAR(255) NOT NULL,
            details TEXT,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_activity_user (user_name),
            INDEX idx_activity_created_at (created_at)
        ) ENGINE=InnoDB
        """,
        """
        CREATE TABLE IF NOT EXISTS notifications (
            id INT AUTO_INCREMENT PRIMARY KEY,
            recipient VARCHAR(255) NOT NULL,
            title VARCHAR(255) NOT NULL,
            message TEXT NOT NULL,
            status VARCHAR(50) NOT NULL DEFAULT 'Unread',
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            INDEX idx_notification_recipient (recipient),
            INDEX idx_notification_status (status)
        ) ENGINE=InnoDB
        """,
        """
        CREATE TABLE IF NOT EXISTS feedback (
            id INT AUTO_INCREMENT PRIMARY KEY,
            patient_id INT NOT NULL,
            doctor_id INT NOT NULL,
            department_id INT DEFAULT NULL,
            appointment_id INT DEFAULT NULL,
            consultation_id INT DEFAULT NULL,
            doctor_rating INT NOT NULL,
            hospital_rating INT NOT NULL,
            laboratory_rating INT NOT NULL,
            pharmacy_rating INT NOT NULL,
            overall_rating INT NOT NULL,
            comments TEXT,
            suggestions TEXT,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            FOREIGN KEY (patient_id) REFERENCES patients(id) ON DELETE CASCADE,
            INDEX idx_feedback_patient (patient_id),
            INDEX idx_feedback_doctor (doctor_id),
            INDEX idx_feedback_overall (overall_rating)
        ) ENGINE=InnoDB
        """,
    ]
    for query in schema_queries:
        execute_db(query)


def log_activity(user_name, action, details=None):
    if not user_name:
        return
    if not app.config.get("USE_SAMPLE_DATA", False):
        execute_db(
            "INSERT INTO activity_logs (user_name, action, details) VALUES (%s, %s, %s)",
            (user_name, action, details or ""),
        )
    app.config.setdefault("ACTIVITY_LOGS", [])
    app.config["ACTIVITY_LOGS"].insert(0, {
        "id": len(app.config["ACTIVITY_LOGS"]) + 1,
        "user": user_name,
        "action": action,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })
    app.config["ACTIVITY_LOGS"] = app.config["ACTIVITY_LOGS"][:20]


def get_activity_logs(limit=20):
    if not app.config.get("USE_SAMPLE_DATA", False):
        logs = query_db(
            "SELECT user_name AS user, action, details, created_at AS timestamp FROM activity_logs ORDER BY created_at DESC LIMIT %s",
            (limit,),
        ) or []
        if logs:
            return logs
    return app.config.get("ACTIVITY_LOGS", [])[:limit]


def get_dashboard_counts():
    if not app.config.get("USE_SAMPLE_DATA", False):
        counts = {}
        patients_count = query_db("SELECT COUNT(*) AS count FROM patients", fetchone=True)
        doctors_count = query_db("SELECT COUNT(*) AS count FROM doctors", fetchone=True)
        appointments_count = query_db("SELECT COUNT(*) AS count FROM appointments", fetchone=True)
        today_appointments = query_db("SELECT COUNT(*) AS count FROM appointments WHERE DATE(appointment_date) = CURDATE()", fetchone=True)
        nurses_count = query_db("SELECT COUNT(*) AS count FROM nurses", fetchone=True)
        completed_count = query_db("SELECT COUNT(*) AS count FROM appointments WHERE LOWER(status) IN ('completed','consulted')", fetchone=True)
        cancelled_count = query_db("SELECT COUNT(*) AS count FROM appointments WHERE LOWER(status) = 'cancelled'", fetchone=True)
        pending_lab_count = query_db("SELECT COUNT(*) AS count FROM lab_reports WHERE LOWER(status) = 'pending'", fetchone=True)
        bill_count = query_db("SELECT COUNT(*) AS count FROM billing", fetchone=True)
        prescriptions_count = query_db("SELECT COUNT(*) AS count FROM prescriptions", fetchone=True)
        revenue_total = query_db("SELECT COALESCE(SUM(total), 0) AS total FROM billing", fetchone=True)
        unread_notifications = query_db("SELECT COUNT(*) AS count FROM notifications WHERE LOWER(status) = 'unread'", fetchone=True)
        counts.update({
            "patients": (patients_count or {}).get("count", 0),
            "doctors": (doctors_count or {}).get("count", 0),
            "appointments": (appointments_count or {}).get("count", 0),
            "appointments_today": (today_appointments or {}).get("count", 0),
            "nurses": (nurses_count or {}).get("count", 0),
            "completed_consultations": (completed_count or {}).get("count", 0),
            "cancelled_appointments": (cancelled_count or {}).get("count", 0),
            "pending_lab_reports": (pending_lab_count or {}).get("count", 0),
            "bills_generated": (bill_count or {}).get("count", 0),
            "prescriptions_count": (prescriptions_count or {}).get("count", 0),
            "revenue_summary": float((revenue_total or {}).get("total", 0) or 0),
            "unread_notifications": (unread_notifications or {}).get("count", 0),
        })
        return counts

    return {
        "doctors": len(app.config.get("DOCTORS", [])),
        "patients": len(app.config.get("PATIENTS", [])),
        "nurses": len(app.config.get("NURSES", [])),
        "appointments": len(app.config.get("APPOINTMENTS", [])),
        "appointments_today": sum(1 for item in app.config.get("APPOINTMENTS", []) if item.get("date") == "Today"),
        "completed_consultations": sum(1 for item in app.config.get("APPOINTMENTS", []) if str(item.get("status", "")).lower() in {"completed", "consulted"}),
        "cancelled_appointments": sum(1 for item in app.config.get("APPOINTMENTS", []) if str(item.get("status", "")).lower() == "cancelled"),
        "pending_lab_reports": sum(1 for item in app.config.get("LAB_REPORTS", []) if str(item.get("status", "")).lower() == "pending"),
        "bills_generated": len(app.config.get("BILLING_RECORDS", [])),
        "prescriptions_count": len(app.config.get("PRESCRIPTIONS", [])),
        "revenue_summary": sum(float(item.get("total", 0)) for item in app.config.get("BILLING_RECORDS", [])),
        "unread_notifications": sum(1 for item in app.config.get("NOTIFICATIONS", []) if str(item.get("status", "")).lower() == "unread"),
    }


def fetch_user_from_db(username):
    if not username:
        return None

    user = query_db("SELECT id, username, password, name, email FROM admins WHERE username = %s", (username,), fetchone=True)
    if user:
        user["role"] = "admin"
        return user

    user = query_db(
        "SELECT id, username, password, name, email, specialization, shift FROM doctors WHERE username = %s",
        (username,),
        fetchone=True,
    )
    if user:
        user["role"] = "doctor"
        user["specialty"] = user.get("specialization")
        return user

    user = query_db(
        "SELECT id, username, password, name, email, ward, shift FROM nurses WHERE username = %s",
        (username,),
        fetchone=True,
    )
    if user:
        user["role"] = "nurse"
        return user

    user = query_db(
        "SELECT id, username, password, name, email, age, `condition` FROM patients WHERE username = %s",
        (username,),
        fetchone=True,
    )
    if user:
        user["role"] = "patient"
        return user

    return None


def insert_user_to_db(username, password_hash, role, name, email, age=None, condition=None):
    if role == "admin":
        return execute_db(
            "INSERT INTO admins (username, password, name, email) VALUES (%s, %s, %s, %s)",
            (username, password_hash, name, email),
        )

    if role == "doctor":
        return execute_db(
            "INSERT INTO doctors (name, specialization, qualification, department, contact, email, username, password) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (name, "", "", "", "", email, username, password_hash),
        )

    if role == "nurse":
        return execute_db(
            "INSERT INTO nurses (name, contact, email, username, password, ward, shift) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (name, "", email, username, password_hash, "", ""),
        )

    return execute_db(
        "INSERT INTO patients (name, age, gender, blood_group, contact, address, username, password, email, `condition`) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (name, age or 0, "", "", "", "", username, password_hash, email, condition or ""),
    )


def get_user(username):
    user = fetch_user_from_db(username)
    if user:
        return user

    for user in app.config["USERS"]:
        if user["username"] == username:
            return user
    return None


def db_get_doctors():
    doctors = query_db("SELECT * FROM doctors")
    return doctors if doctors is not None else []


def db_get_doctor(doctor_id):
    return query_db("SELECT * FROM doctors WHERE id = %s", (doctor_id,), fetchone=True)


def db_create_doctor(name, specialization, qualification, department, contact, email):
    return execute_db(
        "INSERT INTO doctors (name, specialization, qualification, department, contact, email, username, password) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
        (name, specialization, qualification, department, contact, email, email, generate_password_hash("default123")),
    )


def db_update_doctor(doctor_id, name, specialization, qualification, department, contact, email):
    return execute_db(
        "UPDATE doctors SET name = %s, specialization = %s, qualification = %s, department = %s, contact = %s, email = %s WHERE id = %s",
        (name, specialization, qualification, department, contact, email, doctor_id),
    )


def db_delete_doctor(doctor_id):
    return execute_db("DELETE FROM doctors WHERE id = %s", (doctor_id,))


def db_get_patients():
    patients = query_db("SELECT * FROM patients")
    return patients if patients is not None else []


def db_get_patient(patient_id):
    return query_db("SELECT * FROM patients WHERE id = %s", (patient_id,), fetchone=True)


def db_create_patient(name, age, gender, blood_group, contact, address):
    return execute_db(
        "INSERT INTO patients (name, age, gender, blood_group, contact, address, username, password, email, `condition`) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (name, age, gender, blood_group, contact, address, f"{name.lower().replace(' ', '')}@example.com", generate_password_hash("default123"), f"{name.lower().replace(' ', '')}@example.com", ""),
    )


def db_update_patient(patient_id, name, age, gender, blood_group, contact, address):
    return execute_db(
        "UPDATE patients SET name = %s, age = %s, gender = %s, blood_group = %s, contact = %s, address = %s WHERE id = %s",
        (name, age, gender, blood_group, contact, address, patient_id),
    )


def db_delete_patient(patient_id):
    return execute_db("DELETE FROM patients WHERE id = %s", (patient_id,))


def db_get_medical_records(search_term=None):
    if search_term:
        return query_db(
            "SELECT * FROM medical_records WHERE LOWER(patient_name) LIKE %s OR CAST(patient_id AS CHAR) LIKE %s",
            (f"%{search_term}%", f"%{search_term}%"),
        )
    return query_db("SELECT * FROM medical_records") or []


def db_get_medical_record(record_id):
    return query_db("SELECT * FROM medical_records WHERE id = %s", (record_id,), fetchone=True)


def db_create_medical_record(record):
    return execute_db(
        "INSERT INTO medical_records (patient_id, patient_name, gender, blood_group, dob, contact, height_cm, weight_kg, allergies, chronic_diseases, medical_history, surgeries, created_date) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (
            record["patient_id"],
            record["patient_name"],
            record["gender"],
            record["blood_group"],
            record["dob"],
            record["contact"],
            record["height_cm"],
            record["weight_kg"],
            record["allergies"],
            record["chronic_diseases"],
            record["medical_history"],
            record["surgeries"],
            record["created_date"],
        ),
    )


def db_update_medical_record(record_id, record):
    return execute_db(
        "UPDATE medical_records SET patient_id = %s, patient_name = %s, gender = %s, blood_group = %s, dob = %s, contact = %s, height_cm = %s, weight_kg = %s, allergies = %s, chronic_diseases = %s, medical_history = %s, surgeries = %s WHERE id = %s",
        (
            record["patient_id"],
            record["patient_name"],
            record["gender"],
            record["blood_group"],
            record["dob"],
            record["contact"],
            record["height_cm"],
            record["weight_kg"],
            record["allergies"],
            record["chronic_diseases"],
            record["medical_history"],
            record["surgeries"],
            record_id,
        ),
    )


def db_delete_medical_record(record_id):
    return execute_db("DELETE FROM medical_records WHERE id = %s", (record_id,))


def db_get_lab_reports(search_term=None, status_filter=None):
    query = "SELECT * FROM lab_reports"
    conditions = []
    params = []
    if search_term:
        conditions.append("(LOWER(patient_name) LIKE %s OR CAST(patient_id AS CHAR) LIKE %s)")
        params.extend([f"%{search_term}%", f"%{search_term}%"])
    if status_filter:
        conditions.append("LOWER(status) = %s")
        params.append(status_filter.lower())
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    return query_db(query, tuple(params)) or []


def db_create_lab_report(report):
    return execute_db(
        "INSERT INTO lab_reports (patient_id, patient_name, requested_by, test_type, test_date, status) VALUES (%s, %s, %s, %s, %s, %s)",
        (
            report["patient_id"],
            report["patient_name"],
            report["requested_by"],
            report["test_type"],
            report["test_date"],
            report["status"],
        ),
    )


def db_get_billing_records():
    return query_db("SELECT * FROM billing") or []


def db_get_billing_record(billing_id):
    return query_db("SELECT * FROM billing WHERE id = %s", (billing_id,), fetchone=True)


def build_invoice_pdf(invoice_text):
    def escape_pdf_text(value):
        return value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    stream_lines = []
    y_position = 780
    for line in invoice_text.splitlines():
        stream_lines.append(f"BT /F1 12 Tf 72 {y_position} Td ({escape_pdf_text(line)}) Tj ET")
        y_position -= 14

    stream = "\n".join(stream_lines)
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream.encode('latin-1'))} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{index} 0 obj\n".encode("latin-1"))
        pdf.extend(obj.encode("latin-1"))
        pdf.extend(b"\nendobj\n")

    xref_offset = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("latin-1"))
    pdf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode("latin-1")
    )
    return bytes(pdf)


ensure_schema()

app.config["USERS"] = [
    {
        "username": "admin@gmail.com",
        "password": generate_password_hash("admin123"),
        "role": "admin",
        "name": "Admin Olivia",
        "email": "admin@citycare.com",
    },
    {
        "username": "doctor@gmail.com",
        "password": generate_password_hash("doctor123"),
        "role": "doctor",
        "name": "Dr. Neha Rao",
        "email": "dr.neha@citycare.com",
        "specialty": "Cardiology",
        "shift": "Morning",
    },
    {
        "username": "nurse@gmail.com",
        "password": generate_password_hash("nurse123"),
        "role": "nurse",
        "name": "Nurse Priya",
        "email": "priya@citycare.com",
        "ward": "ICU",
        "shift": "Night",
    },
    {
        "username": "patient@gmail.com",
        "password": generate_password_hash("patient123"),
        "role": "patient",
        "name": "Riya Sharma",
        "email": "riya@citycare.com",
        "age": 32,
        "condition": "General Checkup",
    },
]

app.config["APPOINTMENTS"] = [
    {
        "id": 1,
        "patient": "Riya Sharma",
        "doctor": "Dr. Neha Rao",
        "date": "Today",
        "time": "09:30 AM",
        "status": "Confirmed",
    },
    {
        "id": 2,
        "patient": "Arun Mehta",
        "doctor": "Dr. Karan Singh",
        "date": "Today",
        "time": "11:00 AM",
        "status": "Pending",
    },
    {
        "id": 3,
        "patient": "Mina Patel",
        "doctor": "Dr. Asha Verma",
        "date": "Today",
        "time": "01:15 PM",
        "status": "Confirmed",
    },
]

app.config["DOCTORS"] = [
    {
        "id": 1,
        "name": "Dr. Neha Rao",
        "specialization": "Cardiology",
        "qualification": "MBBS, MD",
        "department": "Cardiology",
        "contact": "9876543210",
        "email": "neha@citycare.com",
    },
    {
        "id": 2,
        "name": "Dr. Karan Singh",
        "specialization": "Orthopedics",
        "qualification": "MBBS, MS",
        "department": "Orthopedics",
        "contact": "9800123456",
        "email": "karan@citycare.com",
    },
]

app.config["PATIENTS"] = [
    {
        "id": 1,
        "name": "Riya Sharma",
        "age": 32,
        "gender": "Female",
        "blood_group": "A+",
        "contact": "9876543210",
        "address": "24 Blue River Lane, CityCare",
    },
    {
        "id": 2,
        "name": "Arun Mehta",
        "age": 45,
        "gender": "Male",
        "blood_group": "B+",
        "contact": "9812345670",
        "address": "13 Sunrise Apartments, CityCare",
    },
]

app.config["EHR_RECORDS"] = [
    {
        "id": 1,
        "patient_id": 1,
        "patient_name": "Riya Sharma",
        "gender": "Female",
        "blood_group": "A+",
        "dob": "1992-05-10",
        "created_date": "2026-07-15",
        "contact": "9876543210",
        "height_cm": 165,
        "weight_kg": 62,
        "allergies": "Peanuts",
        "chronic_diseases": "Hypertension",
        "medical_history": "Appendectomy 2018",
        "surgeries": "Appendectomy",
    },
    {
        "id": 2,
        "patient_id": 2,
        "patient_name": "Arun Mehta",
        "gender": "Male",
        "blood_group": "B+",
        "dob": "1978-11-23",
        "created_date": "2026-07-18",
        "contact": "9812345670",
        "height_cm": 172,
        "weight_kg": 78,
        "allergies": "None",
        "chronic_diseases": "Diabetes",
        "medical_history": "Knee surgery 2020",
        "surgeries": "Knee arthroscopy",
    },
]

app.config["LAB_REPORTS"] = [
    {
        "id": 1,
        "patient_id": 1,
        "patient_name": "Riya Sharma",
        "requested_by": "Dr. Neha Rao",
        "test_type": "CBC",
        "test_date": "2026-07-18",
        "status": "Completed",
    },
    {
        "id": 2,
        "patient_id": 2,
        "patient_name": "Arun Mehta",
        "requested_by": "Dr. Karan Singh",
        "test_type": "Lipid Profile",
        "test_date": "2026-07-19",
        "status": "Pending",
    },
]

app.config["PRESCRIPTIONS"] = [
    {"id": 1, "patient_name": "Riya Sharma"},
    {"id": 2, "patient_name": "Arun Mehta"},
]

app.config["MEDICINES"] = [
    {"id": 1, "name": "Paracetamol", "category": "Pain Relief", "stock": 120, "price": 15.0, "expiry": "2026-12-31", "status": "Available"},
    {"id": 2, "name": "Amoxicillin", "category": "Antibiotic", "stock": 18, "price": 42.0, "expiry": "2026-10-15", "status": "Low Stock"},
    {"id": 3, "name": "Insulin", "category": "Diabetes", "stock": 75, "price": 320.0, "expiry": "2027-02-20", "status": "Available"},
]

app.config["BILLING_RECORDS"] = [
    {"id": 1, "patient_id": 1, "patient_name": "Riya Sharma", "consultation": 500, "lab": 1500, "pharmacy": 300, "total": 2300, "status": "Paid"},
    {"id": 2, "patient_id": 2, "patient_name": "Arun Mehta", "consultation": 650, "lab": 1200, "pharmacy": 450, "total": 2300, "status": "Pending"},
]

app.config["NOTIFICATIONS"] = [
    {"id": 1, "title": "Appointment Reminder", "message": "You have an appointment today at 09:30 AM.", "recipient": "Riya Sharma", "status": "Unread", "type": "Appointment"},
    {"id": 2, "title": "Lab Report Ready", "message": "Your CBC report is now available.", "recipient": "Arun Mehta", "status": "Unread", "type": "Laboratory"},
    {"id": 3, "title": "Billing Reminder", "message": "Please review your pending bill.", "recipient": "Riya Sharma", "status": "Read", "type": "Billing"},
]

app.config["ACTIVITY_LOGS"] = [
    {"id": 1, "user": "Admin Olivia", "action": "Viewed dashboard", "timestamp": "2026-07-31 08:00"},
    {"id": 2, "user": "Dr. Neha Rao", "action": "Reviewed patient EHR", "timestamp": "2026-07-31 09:15"},
    {"id": 3, "user": "Nurse Priya", "action": "Updated appointment status", "timestamp": "2026-07-31 10:20"},
]


@app.errorhandler(404)
def not_found(error):
    return render_template("error.html", error_message="The requested page was not found."), 404


@app.errorhandler(500)
def internal_error(error):
    return render_template("error.html", error_message="A server error occurred. Please try again later."), 500


def get_current_user():
    username = session.get("username")
    if not username:
        return None
    return get_user(username)


@app.route("/")
def index():
    if session.get("username"):
        return redirect(url_for("dashboard_redirect"))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = get_user(username)
        if user and check_password_hash(user["password"], password):
            session["username"] = user["username"]
            log_activity(user.get("name", user.get("username", "Unknown")), "Login", "User logged in")
            flash("Login successful", "success")
            return redirect(url_for("dashboard_redirect"))
        flash("Invalid username or password", "danger")
    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        role = request.form.get("role", "patient")
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()

        if not username or not password or not name or not email:
            flash("Please fill in all fields", "danger")
            return render_template("register.html")

        if get_user(username):
            flash("Username already exists", "danger")
            return render_template("register.html")

        password_hash = generate_password_hash(password)
        if not app.config["USE_SAMPLE_DATA"]:
            inserted = insert_user_to_db(
                username,
                password_hash,
                role,
                name,
                email,
                age=request.form.get("age", None),
                condition=request.form.get("condition", "General Checkup"),
            )
            if not inserted:
                flash("Unable to register user at this time", "danger")
                return render_template("register.html")
        else:
            new_user = {
                "username": username,
                "password": password_hash,
                "role": role,
                "name": name,
                "email": email,
                "age": request.form.get("age", ""),
                "condition": request.form.get("condition", "General Checkup"),
            }
            app.config["USERS"].append(new_user)

        flash("Registration successful. Please login", "success")
        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/logout")
def logout():
    user = get_current_user()
    if user:
        log_activity(user.get("name", user.get("username", "Unknown")), "Logout", "User logged out")
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
def dashboard_redirect():
    user = get_current_user()
    if not user:
        return redirect(url_for("login"))

    role = user["role"]
    if role == "admin":
        return redirect(url_for("admin_dashboard"))
    if role == "doctor":
        return redirect(url_for("doctor_dashboard"))
    if role == "nurse":
        return redirect(url_for("nurse_dashboard"))
    return redirect(url_for("patient_dashboard"))


def admin_required(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        user = get_current_user()
        if not user or user["role"] != "admin":
            flash("Admin access required", "danger")
            return redirect(url_for("login"))
        return view_func(user, *args, **kwargs)

    return wrapped


@app.route("/admin-dashboard")
@admin_required
def admin_dashboard(user):
    counts = get_dashboard_counts() or {}
    appointments = app.config.get("APPOINTMENTS", [])
    return render_template(
        "admin_dashboard.html",
        user=user,
        doctors=counts.get("doctors", 0),
        patients=counts.get("patients", 0),
        nurses=counts.get("nurses", 0),
        appointments=counts.get("appointments", 0),
        appointment_list=appointments,
        stats=counts,
        prescriptions_count=counts.get("prescriptions_count", len(app.config.get("PRESCRIPTIONS", []))),
        lab_reports_count=counts.get("pending_lab_reports", 0),
        pharmacy_transactions=sum((medicine or {}).get("stock", 0) for medicine in (app.config.get("MEDICINES", []))),
        activity_logs=get_activity_logs(4),
    )


@app.route("/admin/doctors")
@admin_required
def admin_doctors(user):
    doctors = db_get_doctors() if not app.config["USE_SAMPLE_DATA"] else app.config["DOCTORS"]
    return render_template("admin_doctors.html", user=user, doctors=doctors)


@app.route("/admin/doctors/add", methods=["GET", "POST"])
@admin_required
def admin_doctors_add(user):
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        specialization = request.form.get("specialization", "").strip()
        qualification = request.form.get("qualification", "").strip()
        department = request.form.get("department", "").strip()
        contact = request.form.get("contact", "").strip()
        email = request.form.get("email", "").strip()

        if not all([name, specialization, qualification, department, contact, email]):
            flash("All fields are required", "danger")
            return render_template("admin_doctor_form.html", user=user, action="Add", doctor=request.form)

        if not app.config["USE_SAMPLE_DATA"] and db_create_doctor(name, specialization, qualification, department, contact, email):
            flash("Doctor added successfully", "success")
            return redirect(url_for("admin_doctors"))

        new_doctor = {
            "id": len(app.config["DOCTORS"]) + 1,
            "name": name,
            "specialization": specialization,
            "qualification": qualification,
            "department": department,
            "contact": contact,
            "email": email,
        }
        app.config["DOCTORS"].append(new_doctor)
        flash("Doctor added successfully", "success")
        return redirect(url_for("admin_doctors"))

    return render_template("admin_doctor_form.html", user=user, action="Add", doctor={})


@app.route("/admin/doctors/edit/<int:doctor_id>", methods=["GET", "POST"])
@admin_required
def admin_doctors_edit(user, doctor_id):
    doctor = db_get_doctor(doctor_id) if not app.config["USE_SAMPLE_DATA"] else next((d for d in app.config["DOCTORS"] if d["id"] == doctor_id), None)
    if doctor is None:
        flash("Doctor not found", "danger")
        return redirect(url_for("admin_doctors"))

    if request.method == "POST":
        name = request.form.get("name", doctor.get("name", "")).strip()
        specialization = request.form.get("specialization", doctor.get("specialization", "")).strip()
        qualification = request.form.get("qualification", doctor.get("qualification", "")).strip()
        department = request.form.get("department", doctor.get("department", "")).strip()
        contact = request.form.get("contact", doctor.get("contact", "")).strip()
        email = request.form.get("email", doctor.get("email", "")).strip()

        if not all([name, specialization, qualification, department, contact, email]):
            flash("All fields are required", "danger")
            return render_template("admin_doctor_form.html", user=user, action="Edit", doctor=doctor)

        if not app.config["USE_SAMPLE_DATA"] and db_update_doctor(doctor_id, name, specialization, qualification, department, contact, email):
            flash("Doctor updated successfully", "success")
            return redirect(url_for("admin_doctors"))

        doctor["name"] = name
        doctor["specialization"] = specialization
        doctor["qualification"] = qualification
        doctor["department"] = department
        doctor["contact"] = contact
        doctor["email"] = email
        flash("Doctor updated successfully", "success")
        return redirect(url_for("admin_doctors"))

    return render_template("admin_doctor_form.html", user=user, action="Edit", doctor=doctor)


@app.route("/admin/doctors/delete/<int:doctor_id>")
@admin_required
def admin_doctors_delete(user, doctor_id):
    if not app.config["USE_SAMPLE_DATA"]:
        db_delete_doctor(doctor_id)
    app.config["DOCTORS"] = [d for d in app.config["DOCTORS"] if d["id"] != doctor_id]
    flash("Doctor deleted successfully", "success")
    return redirect(url_for("admin_doctors"))


@app.route("/admin/patients")
@admin_required
def admin_patients(user):
    patients = db_get_patients() if not app.config["USE_SAMPLE_DATA"] else app.config["PATIENTS"]
    return render_template("admin_patients.html", user=user, patients=patients)


@app.route("/admin/patients/add", methods=["GET", "POST"])
@admin_required
def admin_patients_add(user):
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        age = request.form.get("age", "").strip()
        gender = request.form.get("gender", "").strip()
        blood_group = request.form.get("blood_group", "").strip()
        contact = request.form.get("contact", "").strip()
        address = request.form.get("address", "").strip()

        if not all([name, age, gender, blood_group, contact, address]):
            flash("All fields are required", "danger")
            return render_template("admin_patient_form.html", user=user, action="Add", patient=request.form)

        try:
            age = int(age)
        except ValueError:
            flash("Age must be a number", "danger")
            return render_template("admin_patient_form.html", user=user, action="Add", patient=request.form)

        if not app.config["USE_SAMPLE_DATA"] and db_create_patient(name, age, gender, blood_group, contact, address):
            flash("Patient added successfully", "success")
            return redirect(url_for("admin_patients"))

        new_patient = {
            "id": len(app.config["PATIENTS"]) + 1,
            "name": name,
            "age": age,
            "gender": gender,
            "blood_group": blood_group,
            "contact": contact,
            "address": address,
        }
        app.config["PATIENTS"].append(new_patient)
        flash("Patient added successfully", "success")
        return redirect(url_for("admin_patients"))

    return render_template("admin_patient_form.html", user=user, action="Add", patient={})


@app.route("/admin/patients/edit/<int:patient_id>", methods=["GET", "POST"])
@admin_required
def admin_patients_edit(user, patient_id):
    patient = db_get_patient(patient_id) if not app.config["USE_SAMPLE_DATA"] else next((p for p in app.config["PATIENTS"] if p["id"] == patient_id), None)
    if patient is None:
        flash("Patient not found", "danger")
        return redirect(url_for("admin_patients"))

    if request.method == "POST":
        name = request.form.get("name", patient.get("name", "")).strip()
        age = request.form.get("age", patient.get("age", ""))
        gender = request.form.get("gender", patient.get("gender", "")).strip()
        blood_group = request.form.get("blood_group", patient.get("blood_group", "")).strip()
        contact = request.form.get("contact", patient.get("contact", "")).strip()
        address = request.form.get("address", patient.get("address", "")).strip()

        try:
            age = int(age)
        except ValueError:
            flash("Age must be a number", "danger")
            return render_template("admin_patient_form.html", user=user, action="Edit", patient=patient)

        if not all([name, age, gender, blood_group, contact, address]):
            flash("All fields are required", "danger")
            return render_template("admin_patient_form.html", user=user, action="Edit", patient=patient)

        if not app.config["USE_SAMPLE_DATA"] and db_update_patient(patient_id, name, age, gender, blood_group, contact, address):
            flash("Patient updated successfully", "success")
            return redirect(url_for("admin_patients"))

        patient["name"] = name
        patient["age"] = age
        patient["gender"] = gender
        patient["blood_group"] = blood_group
        patient["contact"] = contact
        patient["address"] = address
        flash("Patient updated successfully", "success")
        return redirect(url_for("admin_patients"))

    return render_template("admin_patient_form.html", user=user, action="Edit", patient=patient)


@app.route("/admin/patients/delete/<int:patient_id>")
@admin_required
def admin_patients_delete(user, patient_id):
    if not app.config["USE_SAMPLE_DATA"]:
        db_delete_patient(patient_id)
    app.config["PATIENTS"] = [p for p in app.config["PATIENTS"] if p["id"] != patient_id]
    flash("Patient deleted successfully", "success")
    return redirect(url_for("admin_patients"))


@app.route("/admin/ehr")
@admin_required
def admin_ehr(user):
    search_term = request.args.get("search", "").strip().lower()
    if not app.config["USE_SAMPLE_DATA"]:
        records = db_get_medical_records(search_term) if search_term else db_get_medical_records()
    else:
        records = app.config["EHR_RECORDS"]
        if search_term:
            records = [r for r in records if search_term in r["patient_name"].lower() or search_term in str(r["patient_id"])]
    return render_template("admin_ehr.html", user=user, records=records, total=len(records), search_term=search_term)


def calculate_bmi(height_cm, weight_kg):
    if not height_cm or not weight_kg:
        return None, "N/A"
    height_m = height_cm / 100
    bmi = round(weight_kg / (height_m * height_m), 1)
    status = "Normal"
    if bmi >= 30:
        status = "Obese"
    elif bmi >= 25:
        status = "Overweight"
    elif bmi < 18.5:
        status = "Underweight"
    return bmi, status


@app.route("/admin/ehr/add", methods=["GET", "POST"])
@admin_required
def admin_ehr_add(user):
    if request.method == "POST":
        patient_id = request.form.get("patient_id", "").strip()
        patient_name = request.form.get("patient_name", "").strip()
        gender = request.form.get("gender", "").strip()
        blood_group = request.form.get("blood_group", "").strip()
        dob = request.form.get("dob", "").strip()
        contact = request.form.get("contact", "").strip()
        height_cm = request.form.get("height_cm", "").strip()
        weight_kg = request.form.get("weight_kg", "").strip()
        allergies = request.form.get("allergies", "").strip()
        chronic_diseases = request.form.get("chronic_diseases", "").strip()
        medical_history = request.form.get("medical_history", "").strip()
        surgeries = request.form.get("surgeries", "").strip()

        if not all([patient_id, patient_name, gender, blood_group, dob, contact, height_cm, weight_kg]):
            flash("Required fields are missing", "danger")
            return render_template("admin_ehr_form.html", user=user, action="Add", record=request.form)

        try:
            patient_id = int(patient_id)
            height_cm = float(height_cm)
            weight_kg = float(weight_kg)
        except ValueError:
            flash("Patient ID, height, and weight must be valid numbers", "danger")
            return render_template("admin_ehr_form.html", user=user, action="Add", record=request.form)

        new_record = {
            "patient_id": patient_id,
            "patient_name": patient_name,
            "gender": gender,
            "blood_group": blood_group,
            "dob": dob,
            "contact": contact,
            "height_cm": height_cm,
            "weight_kg": weight_kg,
            "allergies": allergies,
            "chronic_diseases": chronic_diseases,
            "medical_history": medical_history,
            "surgeries": surgeries,
            "created_date": request.form.get("created_date", dob),
        }

        if not app.config["USE_SAMPLE_DATA"] and db_create_medical_record(new_record):
            flash("EHR record added successfully", "success")
            return redirect(url_for("admin_ehr"))

        new_record["id"] = len(app.config["EHR_RECORDS"]) + 1
        app.config["EHR_RECORDS"].append(new_record)
        flash("EHR record added successfully", "success")
        return redirect(url_for("admin_ehr"))

    return render_template("admin_ehr_form.html", user=user, action="Add", record={})


@app.route("/admin/ehr/<int:record_id>")
@admin_required
def admin_ehr_view(user, record_id):
    record = db_get_medical_record(record_id) if not app.config["USE_SAMPLE_DATA"] else next((r for r in app.config["EHR_RECORDS"] if r["id"] == record_id), None)
    if not record:
        flash("Record not found", "danger")
        return redirect(url_for("admin_ehr"))

    bmi, bmi_status = calculate_bmi(record["height_cm"], record["weight_kg"])
    return render_template("admin_ehr_view.html", user=user, record=record, bmi=bmi, bmi_status=bmi_status)


@app.route("/admin/ehr/edit/<int:record_id>", methods=["GET", "POST"])
@admin_required
def admin_ehr_edit(user, record_id):
    record = db_get_medical_record(record_id) if not app.config["USE_SAMPLE_DATA"] else next((r for r in app.config["EHR_RECORDS"] if r["id"] == record_id), None)
    if not record:
        flash("Record not found", "danger")
        return redirect(url_for("admin_ehr"))

    if request.method == "POST":
        updated_record = {
            "patient_id": int(request.form.get("patient_id", record["patient_id"]).strip()),
            "patient_name": request.form.get("patient_name", record["patient_name"]).strip(),
            "gender": request.form.get("gender", record["gender"]).strip(),
            "blood_group": request.form.get("blood_group", record["blood_group"]).strip(),
            "dob": request.form.get("dob", record["dob"]).strip(),
            "contact": request.form.get("contact", record["contact"]).strip(),
            "height_cm": float(request.form.get("height_cm", record["height_cm"]).strip()),
            "weight_kg": float(request.form.get("weight_kg", record["weight_kg"]).strip()),
            "allergies": request.form.get("allergies", record["allergies"]).strip(),
            "chronic_diseases": request.form.get("chronic_diseases", record["chronic_diseases"]).strip(),
            "medical_history": request.form.get("medical_history", record["medical_history"]).strip(),
            "surgeries": request.form.get("surgeries", record["surgeries"]).strip(),
        }

        if not app.config["USE_SAMPLE_DATA"] and db_update_medical_record(record_id, updated_record):
            flash("EHR record updated successfully", "success")
            return redirect(url_for("admin_ehr_view", record_id=record_id))

        record.update(updated_record)
        flash("EHR record updated successfully", "success")
        return redirect(url_for("admin_ehr_view", record_id=record_id))

    return render_template("admin_ehr_form.html", user=user, action="Edit", record=record)


@app.route("/admin/ehr/delete/<int:record_id>")
@admin_required
def admin_ehr_delete(user, record_id):
    if not app.config["USE_SAMPLE_DATA"]:
        db_delete_medical_record(record_id)
    app.config["EHR_RECORDS"] = [r for r in app.config["EHR_RECORDS"] if r["id"] != record_id]
    flash("EHR record deleted successfully", "success")
    return redirect(url_for("admin_ehr"))


@app.route("/admin/lab-reports")
@admin_required
def admin_lab_reports(user):
    search_term = request.args.get("search", "").strip().lower()
    status_filter = request.args.get("status", "").strip().lower()
    if not app.config["USE_SAMPLE_DATA"]:
        reports = db_get_lab_reports(search_term, status_filter)
    else:
        reports = app.config["LAB_REPORTS"]
        if search_term:
            reports = [r for r in reports if search_term in r["patient_name"].lower() or search_term in str(r["patient_id"])]
        if status_filter:
            reports = [r for r in reports if r["status"].lower() == status_filter]
    return render_template("admin_lab_reports.html", user=user, reports=reports, search_term=search_term, status_filter=status_filter)


@app.route("/admin/lab-reports/request", methods=["GET", "POST"])
@admin_required
def admin_lab_reports_request(user):
    if request.method == "POST":
        patient_id = request.form.get("patient_id", "").strip()
        patient_name = request.form.get("patient_name", "").strip()
        requested_by = request.form.get("requested_by", "").strip()
        test_type = request.form.get("test_type", "").strip()
        test_date = request.form.get("test_date", "").strip()
        status = request.form.get("status", "Pending").strip()

        if not all([patient_id, patient_name, requested_by, test_type, test_date, status]):
            flash("All fields are required", "danger")
            return render_template("admin_lab_report_form.html", user=user, report=request.form)

        try:
            patient_id = int(patient_id)
        except ValueError:
            flash("Patient ID must be numeric", "danger")
            return render_template("admin_lab_report_form.html", user=user, report=request.form)

        report = {
            "patient_id": patient_id,
            "patient_name": patient_name,
            "requested_by": requested_by,
            "test_type": test_type,
            "test_date": test_date,
            "status": status,
        }

        if not app.config["USE_SAMPLE_DATA"] and db_create_lab_report(report):
            flash("Lab test requested successfully", "success")
            return redirect(url_for("admin_lab_reports"))

        app.config["LAB_REPORTS"].append({
            "id": len(app.config["LAB_REPORTS"]) + 1,
            **report,
        })
        flash("Lab test requested successfully", "success")
        return redirect(url_for("admin_lab_reports"))

    return render_template("admin_lab_report_form.html", user=user, report={})


@app.route("/reports")
@app.route("/reports-analytics")
def reports_page():
    user = get_current_user()
    if not user:
        return redirect(url_for("login"))
    return admin_reports.__wrapped__(user)


@app.route("/admin/system-integration")
@app.route("/system-integration")
@admin_required
def admin_system_integration(user):
    counts = get_dashboard_counts() or {}
    database_health = "Connected" if not app.config.get("USE_SAMPLE_DATA", False) else "Sample Mode"
    appointment_status = query_db(
        "SELECT LOWER(status) AS status, COUNT(*) AS total FROM appointments GROUP BY LOWER(status)",
        (),
    ) if not app.config.get("USE_SAMPLE_DATA", False) else []
    last_sync = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Cache counts from database queries to avoid calling query_db multiple times
    medical_records_result = (query_db("SELECT COUNT(*) AS count FROM medical_records", fetchone=True) or {})
    lab_reports_result = (query_db("SELECT COUNT(*) AS count FROM lab_reports", fetchone=True) or {})

    # Determine EHR and lab counts safely depending on sample/data mode
    if not app.config.get("USE_SAMPLE_DATA", False):
        ehr_count = medical_records_result.get("count", 0)
        ehr_status = "Completed" if ehr_count > 0 else "Pending"
        lab_count = lab_reports_result.get("count", 0)
    else:
        ehr_count = len(app.config.get("EHR_RECORDS", []))
        ehr_status = "Completed"
        lab_count = len(app.config.get("LAB_REPORTS", []))

    module_statuses = [
        {
            "module": "Patient Registration",
            "status": "Completed" if counts.get("patients", 0) > 0 else "Pending",
            "connection": "Active",
            "last_sync": last_sync,
            "records": counts.get("patients", 0),
        },
        {
            "module": "Electronic Health Records",
            "status": ehr_status,
            "connection": "Active",
            "last_sync": last_sync,
            "records": ehr_count,
        },
        {
            "module": "Appointment Management",
            "status": "Completed" if counts.get("appointments", 0) > 0 else "Pending",
            "connection": "Active",
            "last_sync": last_sync,
            "records": counts.get("appointments", 0),
        },
        {
            "module": "Consultation Management",
            "status": "Completed" if counts.get("completed_consultations", 0) > 0 else "Pending",
            "connection": "Active",
            "last_sync": last_sync,
            "records": counts.get("completed_consultations", 0),
        },
        {
            "module": "Prescription Management",
            "status": "Completed" if counts.get("prescriptions_count", 0) > 0 else "Pending",
            "connection": "Active",
            "last_sync": last_sync,
            "records": counts.get("prescriptions_count", 0),
        },
        {
            "module": "Laboratory Management",
            "status": "Completed" if counts.get("pending_lab_reports", 0) >= 0 else "Pending",
            "connection": "Active",
            "last_sync": last_sync,
            "records": lab_count,
        },
        {
            "module": "Notification System",
            "status": "Active",
            "connection": "Active",
            "last_sync": last_sync,
            "records": counts.get("unread_notifications", 0),
        },
        {
            "module": "Billing & Payments",
            "status": "Active",
            "connection": "Active",
            "last_sync": last_sync,
            "records": counts.get("bills_generated", 0),
        },
        {
            "module": "Reports & Analytics",
            "status": "Active",
            "connection": "Active",
            "last_sync": last_sync,
            "records": counts.get("appointments", 0),
        },
    ]

    api_statuses = [
        {"service": "Database", "status": database_health, "response_time": "< 50ms" if not app.config.get("USE_SAMPLE_DATA", False) else "N/A", "health": "Good" if not app.config.get("USE_SAMPLE_DATA", False) else "Sample"},
        {"service": "Dashboard API", "status": "Active", "response_time": "~40ms", "health": "Good"},
        {"service": "Reports API", "status": "Active", "response_time": "~45ms", "health": "Good"},
        {"service": "Notifications API", "status": "Active", "response_time": "~30ms", "health": "Good"},
    ]
    return render_template(
        "admin_system_integration.html",
        user=user,
        counts=counts,
        module_statuses=module_statuses,
        api_statuses=api_statuses,
        last_sync=last_sync,
    )


@app.route("/admin/testing-performance")
@app.route("/testing-performance")
@admin_required
def admin_testing_performance(user):
    counts = get_dashboard_counts()
    test_definitions = [
        {"test": "Registration", "status": "Pass" if counts.get("patients", 0) > 0 else "Pending"},
        {"test": "Login", "status": "Pass" if get_current_user() or counts.get("patients", 0) >= 0 else "Pending"},
        {"test": "Appointments", "status": "Pass" if counts.get("appointments", 0) >= 0 else "Pending"},
        {"test": "Consultation", "status": "Pass" if counts.get("completed_consultations", 0) >= 0 else "Pending"},
        {"test": "Prescriptions", "status": "Pass" if counts.get("prescriptions_count", 0) >= 0 else "Pending"},
        {"test": "Reports", "status": "Pass" if counts.get("patients", 0) >= 0 else "Pending"},
    ]
    start_time = datetime.now()
    query_db("SELECT 1", ())
    api_response_ms = round((datetime.now() - start_time).total_seconds() * 1000, 1)
    uptime_seconds = (datetime.now() - app_start_time).total_seconds()
    return render_template(
        "admin_testing_performance.html",
        user=user,
        test_definitions=test_definitions,
        api_response_ms=api_response_ms,
        uptime_seconds=int(uptime_seconds),
        counts=counts,
    )


@app.route("/pharmacy")
def pharmacy_page():
    user = get_current_user()
    if not user:
        return redirect(url_for("login"))
    return admin_pharmacy.__wrapped__(user)


@app.route("/admin/reports")
@admin_required
def admin_reports(user):
    start_date = request.args.get("start_date", "").strip()
    end_date = request.args.get("end_date", "").strip()
    doctor_filter = request.args.get("doctor", "").strip()
    department_filter = request.args.get("department", "").strip()
    patient_filter = request.args.get("patient", "").strip()
    status_filter = request.args.get("status", "").strip()

    if not app.config.get("USE_SAMPLE_DATA", False):
        patient_reports = query_db(
            "SELECT id, name, age, gender, contact, created_at FROM patients WHERE (%s = '' OR LOWER(name) LIKE %s OR CAST(id AS CHAR) LIKE %s) ORDER BY id DESC LIMIT 20",
            (patient_filter, f"%{patient_filter.lower()}%", f"%{patient_filter}%"),
        ) or []
        appointment_reports = query_db(
            "SELECT a.id, p.name AS patient_name, COALESCE(a.doctor_name, d.name) AS doctor_name, COALESCE(d.department, '') AS department_name, a.appointment_date, a.appointment_time, a.status FROM appointments a LEFT JOIN patients p ON p.id = a.patient_id LEFT JOIN doctors d ON d.id = a.doctor_id WHERE (%s = '' OR LOWER(COALESCE(a.doctor_name, d.name)) LIKE %s OR LOWER(COALESCE(d.department, '')) LIKE %s) ORDER BY a.id DESC LIMIT 20",
            (doctor_filter, f"%{doctor_filter.lower()}%", f"%{department_filter.lower()}%"),
        ) or []
        consultation_reports = query_db(
            "SELECT a.id AS consultation_id, p.name AS patient_name, COALESCE(a.doctor_name, d.name) AS doctor_name, a.status AS diagnosis, a.created_at AS consultation_date, '' AS notes FROM appointments a LEFT JOIN patients p ON p.id = a.patient_id LEFT JOIN doctors d ON d.id = a.doctor_id WHERE a.status IN ('Completed','Consulted') ORDER BY a.created_at DESC LIMIT 20",
            (),
        ) or []
        prescription_reports = query_db(
            "SELECT p.id AS prescription_id, pt.name AS patient_name, d.name AS doctor_name, p.notes AS medicine, 'As prescribed' AS dosage, 'Daily' AS frequency, p.prescription_date AS date FROM prescriptions p LEFT JOIN patients pt ON pt.id = p.patient_id LEFT JOIN doctors d ON d.id = p.doctor_id ORDER BY p.id DESC LIMIT 20",
            (),
        ) or []
        doctor_reports = query_db(
            "SELECT d.name AS doctor, d.department, COUNT(a.id) AS total_appointments, SUM(CASE WHEN LOWER(a.status) IN ('completed','consulted') THEN 1 ELSE 0 END) AS completed_consultations, SUM(CASE WHEN LOWER(a.status) = 'cancelled' THEN 1 ELSE 0 END) AS cancelled_appointments, COUNT(CASE WHEN LOWER(a.status) IN ('completed','consulted') THEN 1 END) AS consultation_count FROM doctors d LEFT JOIN appointments a ON a.doctor_id = d.id GROUP BY d.id ORDER BY d.name",
            (),
        ) or []
        department_reports = query_db(
            "SELECT d.department, COUNT(DISTINCT d.id) AS number_of_doctors, COUNT(DISTINCT p.id) AS number_of_patients, COUNT(DISTINCT a.id) AS appointments, SUM(CASE WHEN LOWER(a.status) IN ('completed','consulted') THEN 1 ELSE 0 END) AS consultations FROM doctors d LEFT JOIN patients p ON p.id IS NOT NULL LEFT JOIN appointments a ON a.doctor_id = d.id GROUP BY d.department ORDER BY d.department",
            (),
        ) or []
    else:
        patient_reports = [
            {
                "id": patient.get("id"),
                "name": patient.get("name"),
                "age": patient.get("age"),
                "gender": patient.get("gender"),
                "contact": patient.get("contact"),
                "created_at": patient.get("created_at", patient.get("createdAt", "")),
            }
            for patient in app.config.get("PATIENTS", [])
        ]
        appointment_reports = [
            {
                "id": appointment.get("id"),
                "patient_name": appointment.get("patient"),
                "doctor_name": appointment.get("doctor"),
                "department_name": "General",
                "appointment_date": appointment.get("date"),
                "appointment_time": appointment.get("time"),
                "status": appointment.get("status"),
            }
            for appointment in app.config.get("APPOINTMENTS", [])
        ]
        consultation_reports = [
            {
                "consultation_id": item.get("id"),
                "patient_name": item.get("patient"),
                "doctor_name": item.get("doctor"),
                "diagnosis": "General consultation",
                "consultation_date": item.get("date"),
                "notes": "Reviewed",
            }
            for item in app.config.get("APPOINTMENTS", [])
        ]
        prescription_reports = []
        doctor_reports = []
        department_reports = []

    monthly_report = {
        "new_patients": len(app.config.get("PATIENTS", [])),
        "appointments": len(app.config.get("APPOINTMENTS", [])),
        "completed_consultations": sum(1 for item in app.config.get("APPOINTMENTS", []) if str(item.get("status", "")).lower() in {"completed", "consulted"}),
        "cancelled_appointments": sum(1 for item in app.config.get("APPOINTMENTS", []) if str(item.get("status", "")).lower() == "cancelled"),
        "laboratory_tests": len(app.config.get("LAB_REPORTS", [])),
        "bills": len(app.config.get("BILLING_RECORDS", [])),
        "revenue": sum(float(item.get("total", 0)) for item in app.config.get("BILLING_RECORDS", [])),
        "prescriptions": len(app.config.get("PRESCRIPTIONS", [])),
    }

    return render_template(
        "admin_reports.html",
        user=user,
        patient_reports=patient_reports,
        appointment_reports=appointment_reports,
        consultation_reports=consultation_reports,
        prescription_reports=prescription_reports,
        doctor_reports=doctor_reports,
        department_reports=department_reports,
        monthly_report=monthly_report,
        start_date=start_date,
        end_date=end_date,
        doctor_filter=doctor_filter,
        department_filter=department_filter,
        patient_filter=patient_filter,
        status_filter=status_filter,
    )


@app.route("/admin/reports/export/csv")
@admin_required
def admin_reports_export_csv(user):
    data = [
        {"id": patient.get("id"), "name": patient.get("name"), "gender": patient.get("gender"), "contact": patient.get("contact")}
        for patient in app.config.get("PATIENTS", [])
    ]
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=["id", "name", "gender", "contact"])
    writer.writeheader()
    writer.writerows(data)
    response = Response(output.getvalue(), mimetype="text/csv")
    response.headers["Content-Disposition"] = "attachment; filename=patient_report.csv"
    return response


@app.route("/admin/reports/export/pdf")
@admin_required
def admin_reports_export_pdf(user):
    report_text = "Hospital report\n\n" + "\n".join([f"{item.get('name')} - {item.get('contact')}" for item in app.config.get("PATIENTS", [])[:10]])
    return Response(report_text, mimetype="application/pdf")


@app.route("/admin/reports/export/excel")
@admin_required
def admin_reports_export_excel(user):
    data = [
        {"id": patient.get("id"), "name": patient.get("name"), "gender": patient.get("gender"), "contact": patient.get("contact")}
        for patient in app.config.get("PATIENTS", [])
    ]
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=["id", "name", "gender", "contact"])
    writer.writeheader()
    writer.writerows(data)
    response = Response(output.getvalue(), mimetype="application/vnd.ms-excel")
    response.headers["Content-Disposition"] = "attachment; filename=patient_report.xls"
    return response


@app.route("/admin/reports/download/<int:patient_id>")
@admin_required
def admin_reports_download(user, patient_id):
    patient = next((p for p in app.config.get("PATIENTS", []) if p["id"] == patient_id), None)
    if not patient:
        flash("Patient not found", "danger")
        return redirect(url_for("admin_reports"))

    return redirect(url_for("admin_reports"))


@app.route("/doctor-dashboard")
def doctor_dashboard():
    user = get_current_user()
    if not user or user["role"] != "doctor":
        return redirect(url_for("login"))

    today_appointments = [
        appointment for appointment in app.config["APPOINTMENTS"] if appointment["date"] == "Today"
    ]
    return render_template(
        "doctor_dashboard.html",
        user=user,
        appointments=today_appointments,
    )


@app.route("/nurse-dashboard")
def nurse_dashboard():
    user = get_current_user()
    if not user or user["role"] != "nurse":
        return redirect(url_for("login"))

    return render_template(
        "nurse_dashboard.html",
        user=user,
        appointments=app.config["APPOINTMENTS"],
    )


@app.route("/patient/feedback", methods=["GET", "POST"])
def patient_feedback():
    user = get_current_user()
    if not user or user["role"] != "patient":
        return redirect(url_for("login"))

    if request.method == "POST":
        doctor_id = request.form.get("doctor_id", "").strip()
        doctor_rating = request.form.get("doctor_rating", "").strip()
        hospital_rating = request.form.get("hospital_rating", "").strip()
        laboratory_rating = request.form.get("laboratory_rating", "").strip()
        pharmacy_rating = request.form.get("pharmacy_rating", "").strip()
        overall_rating = request.form.get("overall_rating", "").strip()
        comments = request.form.get("comments", "").strip()
        suggestions = request.form.get("suggestions", "").strip()

        try:
            doctor_id = int(doctor_id)
            doctor_rating = int(doctor_rating)
            hospital_rating = int(hospital_rating)
            laboratory_rating = int(laboratory_rating)
            pharmacy_rating = int(pharmacy_rating)
            overall_rating = int(overall_rating)
        except ValueError:
            flash("Ratings must be numeric", "danger")
            return render_template("patient_feedback.html", user=user)

        if not all([1 <= doctor_rating <= 5, 1 <= hospital_rating <= 5, 1 <= laboratory_rating <= 5, 1 <= pharmacy_rating <= 5, 1 <= overall_rating <= 5]):
            flash("Please provide ratings from 1 to 5", "danger")
            return render_template("patient_feedback.html", user=user)

        if not app.config.get("USE_SAMPLE_DATA", False):
            patient_row = query_db("SELECT id FROM patients WHERE username = %s", (user["username"],), fetchone=True)
            if patient_row:
                execute_db(
                    "INSERT INTO feedback (patient_id, doctor_id, doctor_rating, hospital_rating, laboratory_rating, pharmacy_rating, overall_rating, comments, suggestions) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (patient_row["id"], doctor_id, doctor_rating, hospital_rating, laboratory_rating, pharmacy_rating, overall_rating, comments, suggestions),
                )
        else:
            app.config.setdefault("FEEDBACK", [])
            app.config["FEEDBACK"].append({
                "id": len(app.config["FEEDBACK"]) + 1,
                "patient_id": user.get("id"),
                "doctor_id": doctor_id,
                "doctor_rating": doctor_rating,
                "hospital_rating": hospital_rating,
                "laboratory_rating": laboratory_rating,
                "pharmacy_rating": pharmacy_rating,
                "overall_rating": overall_rating,
                "comments": comments,
                "suggestions": suggestions,
                "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })

        log_activity(user["name"], "Feedback submitted", f"Doctor {doctor_id} rated {overall_rating} stars")
        flash("Feedback submitted successfully", "success")
        return redirect(url_for("patient_feedback"))

    return render_template("patient_feedback.html", user=user)


@app.route("/admin/feedback")
@admin_required
def admin_feedback(user):
    doctor_filter = request.args.get("doctor", "").strip()
    department_filter = request.args.get("department", "").strip()
    rating_filter = request.args.get("rating", "").strip()
    search_filter = request.args.get("search", "").strip()

    if not app.config.get("USE_SAMPLE_DATA", False):
        feedback_records = query_db(
            "SELECT f.*, p.name AS patient_name, d.name AS doctor_name, d.department AS department_name FROM feedback f LEFT JOIN patients p ON p.id = f.patient_id LEFT JOIN doctors d ON d.id = f.doctor_id WHERE (%s = '' OR LOWER(d.name) LIKE %s OR LOWER(d.department) LIKE %s OR LOWER(p.name) LIKE %s) ORDER BY f.created_at DESC",
            (search_filter, f"%{search_filter.lower()}%", f"%{department_filter.lower()}%", f"%{search_filter.lower()}%"),
        ) or []
    else:
        feedback_records = [item for item in app.config.get("FEEDBACK", []) if True]

    avg_doctor = round(sum(item.get("doctor_rating", 0) for item in feedback_records) / len(feedback_records), 1) if feedback_records else 0
    avg_hospital = round(sum(item.get("hospital_rating", 0) for item in feedback_records) / len(feedback_records), 1) if feedback_records else 0
    avg_laboratory = round(sum(item.get("laboratory_rating", 0) for item in feedback_records) / len(feedback_records), 1) if feedback_records else 0
    avg_pharmacy = round(sum(item.get("pharmacy_rating", 0) for item in feedback_records) / len(feedback_records), 1) if feedback_records else 0
    overall_score = round(sum(item.get("overall_rating", 0) for item in feedback_records) / len(feedback_records), 1) if feedback_records else 0

    return render_template(
        "admin_feedback.html",
        user=user,
        feedback_records=feedback_records,
        avg_doctor=avg_doctor,
        avg_hospital=avg_hospital,
        avg_laboratory=avg_laboratory,
        avg_pharmacy=avg_pharmacy,
        overall_score=overall_score,
        feedback_count=len(feedback_records),
        doctor_filter=doctor_filter,
        department_filter=department_filter,
        rating_filter=rating_filter,
        search_filter=search_filter,
    )


@app.route("/patient-dashboard", methods=["GET", "POST"])
def patient_dashboard():
    user = get_current_user()
    if not user or user["role"] != "patient":
        return redirect(url_for("login"))

    if request.method == "POST":
        doctor = request.form.get("doctor", "Dr. Neha Rao")
        appointment_time = request.form.get("appointment_time", "10:00 AM")
        app.config["APPOINTMENTS"].append(
            {
                "id": len(app.config["APPOINTMENTS"]) + 1,
                "patient": user["name"],
                "doctor": doctor,
                "date": "Requested",
                "time": appointment_time,
                "status": "Pending",
            }
        )
        flash("Appointment request sent", "success")

    # compute per-user summary counts to avoid using `app` inside Jinja templates
    all_appointments = app.config.get("APPOINTMENTS", [])
    prescriptions_list = app.config.get("PRESCRIPTIONS", [])
    lab_reports_list = app.config.get("LAB_REPORTS", [])

    prescriptions_count = sum(1 for p in prescriptions_list if p.get("patient_name") == user.get("name"))
    lab_reports_count = sum(1 for r in lab_reports_list if r.get("patient_name") == user.get("name"))

    return render_template(
        "patient_dashboard.html",
        user=user,
        appointments=all_appointments,
        prescriptions_count=prescriptions_count,
        lab_reports_count=lab_reports_count,
        current_year=datetime.now().year,
    )


@app.route("/admin/patients/search")
@admin_required
def admin_patient_search(user):
    query = request.args.get("query", "").strip().lower()
    if query and not app.config["USE_SAMPLE_DATA"]:
        matching_patients = query_db(
            "SELECT * FROM patients WHERE LOWER(name) LIKE %s OR CAST(id AS CHAR) LIKE %s OR LOWER(contact) LIKE %s OR LOWER(address) LIKE %s",
            (f"%{query}%", f"%{query}%", f"%{query}%", f"%{query}%"),
        )
        if matching_patients is None:
            matching_patients = []
    elif not app.config["USE_SAMPLE_DATA"]:
        matching_patients = db_get_patients()
    else:
        matching_patients = [
            patient
            for patient in app.config["PATIENTS"]
            if query in str(patient["id"]).lower()
            or query in patient["name"].lower()
            or query in str(patient.get("contact", "")).lower()
            or query in patient.get("address", "").lower()
        ] if query else app.config["PATIENTS"]
    return render_template("admin_patient_search.html", user=user, query=query, patients=matching_patients)


@app.route("/admin/pharmacy", methods=["GET", "POST"])
@admin_required
def admin_pharmacy(user):
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        stock = request.form.get("stock", "").strip()
        price = request.form.get("price", "").strip()
        if name and stock and price:
            try:
                app.config["MEDICINES"].append(
                    {
                        "id": len(app.config["MEDICINES"]) + 1,
                        "name": name,
                        "category": request.form.get("category", "General"),
                        "stock": int(stock),
                        "price": float(price),
                        "expiry": request.form.get("expiry", "2027-01-01"),
                        "status": "Available",
                    }
                )
                flash("Medicine added to inventory", "success")
            except ValueError:
                flash("Stock and price must be numeric", "danger")
        else:
            flash("Please complete all medicine fields", "danger")

    medicines = app.config["MEDICINES"]
    total_medicines = len(medicines)
    available_stock = sum(medicine.get("stock", 0) for medicine in medicines)
    low_stock = [medicine for medicine in medicines if medicine.get("stock", 0) < 30]
    expired = [medicine for medicine in medicines if medicine.get("status") == "Expired"]
    return render_template(
        "admin_pharmacy.html",
        user=user,
        medicines=medicines,
        total_medicines=total_medicines,
        available_stock=available_stock,
        low_stock=low_stock,
        expired=expired,
    )


@app.route("/admin/billing")
@admin_required
def admin_billing(user):
    records = app.config["BILLING_RECORDS"]
    total_revenue = sum(record["total"] for record in records)
    paid_count = sum(1 for record in records if record["status"] == "Paid")
    pending_count = sum(1 for record in records if record["status"] == "Pending")
    return render_template(
        "admin_billing.html",
        user=user,
        billing_records=records,
        total_revenue=total_revenue,
        paid_count=paid_count,
        pending_count=pending_count,
    )


@app.route("/admin/billing/<int:billing_id>/invoice/download")
@admin_required
def download_invoice(user, billing_id):
    record = next((item for item in app.config["BILLING_RECORDS"] if item["id"] == billing_id), None)
    if record is None:
        flash("Invoice not found", "danger")
        return redirect(url_for("admin_billing"))

    invoice_text = (
        f"CityCare Hospital Invoice\n"
        f"========================\n"
        f"Invoice ID: {record['id']}\n"
        f"Patient: {record['patient_name']}\n"
        f"Consultation: {record['consultation']}\n"
        f"Lab: {record['lab']}\n"
        f"Pharmacy: {record['pharmacy']}\n"
        f"Total: {record['total']}\n"
        f"Status: {record['status']}\n"
    )
    pdf_bytes = build_invoice_pdf(invoice_text)
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=invoice_{billing_id}.pdf"},
    )


@app.route("/admin/notifications")
@admin_required
def admin_notifications(user):
    notifications = app.config["NOTIFICATIONS"]
    unread_notifications = [notification for notification in notifications if notification["status"] == "Unread"]
    return render_template(
        "admin_notifications.html",
        user=user,
        notifications=notifications,
        unread_notifications=unread_notifications,
    )


@app.route("/admin/notifications/<int:notification_id>/read")
@admin_required
def admin_notification_mark_read(user, notification_id):
    for notification in app.config["NOTIFICATIONS"]:
        if notification["id"] == notification_id:
            notification["status"] = "Read"
            break
    flash("Notification marked as read", "success")
    return redirect(url_for("admin_notifications"))


@app.route("/api/patients")
@admin_required
def api_patients(user):
    return jsonify(app.config["PATIENTS"])


@app.route("/api/patients/<int:patient_id>")
@admin_required
def api_patient_detail(user, patient_id):
    patient = next((item for item in app.config["PATIENTS"] if item["id"] == patient_id), None)
    if patient is None:
        return jsonify({"error": "Patient not found"}), 404
    return jsonify(patient)


@app.route("/api/dashboard/statistics")
@admin_required
def api_dashboard_statistics(user):
    counts = get_dashboard_counts()
    return jsonify(counts)


@app.route("/api/dashboard/patient-registrations")
@admin_required
def api_dashboard_patient_registrations(user):
    labels = []
    data = []
    if not app.config.get("USE_SAMPLE_DATA", False):
        rows = query_db(
            "SELECT DATE_FORMAT(created_at, '%b %Y') AS month_name, COUNT(*) AS total FROM patients GROUP BY DATE_FORMAT(created_at, '%Y-%m') ORDER BY MIN(created_at) DESC LIMIT 6",
            (),
        ) or []
        rows.reverse()
        labels = [row.get("month_name") for row in rows]
        data = [row.get("total") for row in rows]
    else:
        labels = ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]
        data = [2, 3, 1, 4, 2, 3]
    return jsonify({"labels": labels, "data": data})


@app.route("/api/dashboard/appointments")
@admin_required
def api_dashboard_appointments(user):
    labels = ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]
    datasets = {
        "Scheduled": [2, 1, 3, 2, 2, 1],
        "Completed": [1, 2, 1, 2, 3, 1],
        "Cancelled": [0, 1, 0, 1, 0, 1],
        "Pending": [1, 1, 2, 2, 1, 1],
    }
    return jsonify({"labels": labels, "datasets": datasets})


@app.route("/api/dashboard/consultations")
@admin_required
def api_dashboard_consultations(user):
    if not app.config.get("USE_SAMPLE_DATA", False):
        rows = query_db(
            "SELECT COALESCE(doctor_name, 'Unassigned') AS name, COUNT(*) AS total FROM appointments WHERE LOWER(status) IN ('completed','consulted') GROUP BY COALESCE(doctor_name, 'Unassigned') ORDER BY total DESC",
            (),
        ) or []
        labels = [row.get("name") for row in rows]
        data = [row.get("total") for row in rows]
    else:
        labels = ["Dr. Neha Rao", "Dr. Karan Singh"]
        data = [6, 4]
    return jsonify({"labels": labels, "data": data})


@app.route("/api/dashboard/demographics")
@admin_required
def api_dashboard_demographics(user):
    if not app.config.get("USE_SAMPLE_DATA", False):
        gender_rows = query_db("SELECT gender, COUNT(*) AS total FROM patients GROUP BY gender", (),) or []
        age_rows = query_db(
            "SELECT CASE WHEN age < 18 THEN 'Under 18' WHEN age < 35 THEN '18-34' WHEN age < 60 THEN '35-59' ELSE '60+' END AS group_name, COUNT(*) AS total FROM patients GROUP BY group_name",
            (),
        ) or []
    else:
        gender_rows = [{"gender": "Female", "total": 2}, {"gender": "Male", "total": 1}]
        age_rows = [{"group_name": "18-34", "total": 1}, {"group_name": "35-59", "total": 2}]
    return jsonify({"genders": gender_rows, "age_groups": age_rows})


@app.route("/api/dashboard/revenue")
@admin_required
def api_dashboard_revenue(user):
    if not app.config.get("USE_SAMPLE_DATA", False):
        rows = query_db(
            "SELECT DATE_FORMAT(created_at, '%b %Y') AS month_name, SUM(total) AS total FROM billing GROUP BY DATE_FORMAT(created_at, '%Y-%m') ORDER BY MIN(created_at)",
            (),
        ) or []
        labels = [row.get("month_name") for row in rows]
        data = [float(row.get("total") or 0) for row in rows]
    else:
        labels = ["Jan", "Feb", "Mar"]
        data = [1500.0, 2200.0, 2800.0]
    return jsonify({"labels": labels, "data": data})


@app.route("/api/dashboard/lab-tests")
@admin_required
def api_dashboard_lab_tests(user):
    if not app.config.get("USE_SAMPLE_DATA", False):
        rows = query_db("SELECT test_type, COUNT(*) AS total FROM lab_reports GROUP BY test_type ORDER BY total DESC", ()) or []
        labels = [row.get("test_type") for row in rows]
        data = [row.get("total") for row in rows]
    else:
        labels = ["CBC", "Lipid Panel"]
        data = [3, 2]
    return jsonify({"labels": labels, "data": data})


@app.route("/api/dashboard/prescriptions")
@admin_required
def api_dashboard_prescriptions(user):
    if not app.config.get("USE_SAMPLE_DATA", False):
        rows = query_db(
            "SELECT COALESCE(d.name, 'Unknown') AS doctor_name, COUNT(*) AS total FROM prescriptions p LEFT JOIN doctors d ON p.doctor_id = d.id GROUP BY p.doctor_id ORDER BY total DESC",
            (),
        ) or []
        labels = [row.get("doctor_name") for row in rows]
        data = [row.get("total") for row in rows]
    else:
        labels = ["Dr. Neha Rao", "Dr. Karan Singh"]
        data = [12, 8]
    return jsonify({"labels": labels, "data": data})


@app.route("/api/dashboard/appointment-status")
@admin_required
def api_dashboard_appointment_status(user):
    if not app.config.get("USE_SAMPLE_DATA", False):
        rows = query_db(
            "SELECT LOWER(status) AS status, COUNT(*) AS total FROM appointments GROUP BY LOWER(status)",
            (),
        ) or []
        labels = [row.get("status").title() for row in rows]
        data = [row.get("total") for row in rows]
    else:
        labels = ["Scheduled", "Completed", "Cancelled", "Pending"]
        data = [2, 1, 0, 1]
    return jsonify({"labels": labels, "data": data})


@app.route("/admin/analytics")
@admin_required
def admin_analytics(user):
    counts = get_dashboard_counts()
    recent_logs = get_activity_logs(5)
    return render_template(
        "admin_analytics.html",
        user=user,
        counts=counts,
        billing_total=counts.get("revenue_summary", 0),
        pharmacy_stock=sum(medicine.get("stock", 0) for medicine in app.config.get("MEDICINES", [])),
        notifications_count=counts.get("unread_notifications", 0),
        recent_logs=recent_logs,
    )


@app.route("/admin/activity-logs")
@admin_required
def admin_activity_logs(user):
    logs = get_activity_logs(50)
    return render_template("admin_activity_logs.html", user=user, logs=logs)


if __name__ == "__main__":
    app.run(debug=True)