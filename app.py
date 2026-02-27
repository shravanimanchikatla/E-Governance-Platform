from flask import Flask, render_template, request, redirect, url_for, session, flash
import mysql.connector
from datetime import datetime
import random
import os
from werkzeug.utils import secure_filename
from fraud_engine import evaluate_application   # ✅ FRAUD ENGINE IMPORT

app = Flask(__name__)
app.secret_key = "secret123"

# ================= DATABASE CONNECTION =================
def get_db_connection():
    return mysql.connector.connect(
        host="localhost",
        user="root",
        password="Shravani@2006",
        database="e_govt"
    )

# ================= GENERATE APPLICATION ID =================
def generate_application_id():
    return "NSP" + datetime.now().strftime("%Y%m%d%H%M%S")

# ================= HOME =================
@app.route("/")
@app.route("/home")
def home():
    return render_template("home.html")

# ================= REGISTER =================
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name")
        email = request.form.get("email")
        password = request.form.get("password")
        role = request.form.get("role")

        try:
            conn = get_db_connection()
            cursor = conn.cursor()

            cursor.execute(
                "INSERT INTO users (name, email, password, role) VALUES (%s, %s, %s, %s)",
                (name, email, password, role)
            )

            conn.commit()
            cursor.close()
            conn.close()

            return redirect(url_for("login"))

        except mysql.connector.Error as err:
            return f"Database Error: {err}"

    return render_template("register.html")

# ================= LOGIN =================
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email")
        password = request.form.get("password")

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute(
            "SELECT * FROM users WHERE email=%s AND password=%s",
            (email, password)
        )

        user = cursor.fetchone()

        if user:
            session["user_id"] = user["id"]
            session["role"] = user["role"]

            # Log login activity
            cursor.execute("""
                INSERT INTO login_logs (user_id, email, role)
                VALUES (%s, %s, %s)
            """, (
                user["id"],
                user["email"],
                user["role"]
            ))

            conn.commit()
            cursor.close()
            conn.close()

            # Redirect based on DATABASE role only
            if user["role"] == "citizen":
                return redirect(url_for("citizen_dashboard"))
            elif user["role"] == "clerk":
                return redirect(url_for("clerk_dashboard"))
            elif user["role"] == "supervisor":
                return redirect(url_for("supervisor_dashboard"))
        else:
            cursor.close()
            conn.close()
            return "Invalid email or password"

    return render_template("login.html")

# ================= LOGOUT =================
@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

# ================= DASHBOARDS =================
@app.route("/citizen")
def citizen_dashboard(): 
    if "user_id" not in session or session["role"] != "citizen":
        return redirect(url_for("login")) 
    return render_template("citizen_dashboard.html")
@app.route('/clerk_dashboard')
def clerk_dashboard():
    if "user_id" not in session or session["role"] != "clerk":
        return redirect(url_for("login"))

    conn = get_db_connection()

    # Use buffered cursors
    cursor = conn.cursor(dictionary=True, buffered=True)

    # Clerk Name
    cursor.execute("SELECT name FROM users WHERE id=%s", (session["user_id"],))
    clerk = cursor.fetchone()
    clerk_name = clerk['name']

    # Total applications assigned to this clerk
    cursor.execute("""
        SELECT COUNT(*) AS total
        FROM nsp_applications
        WHERE assigned_clerk_id = %s
    """, (session["user_id"],))
    total = cursor.fetchone()['total']

    # Pending
    cursor.execute("""
        SELECT COUNT(*) AS pending
        FROM nsp_applications
        WHERE status='Pending Clerk Review'
        AND assigned_clerk_id = %s
    """, (session["user_id"],))
    pending = cursor.fetchone()['pending']

    # Processing
    cursor.execute("""
        SELECT COUNT(*) AS processing
        FROM nsp_applications
        WHERE status='Processing'
        AND assigned_clerk_id = %s
    """, (session["user_id"],))
    processing = cursor.fetchone()['processing']

    # Alerts
    cursor.execute("""
        SELECT COUNT(*) AS alerts
        FROM nsp_applications
        WHERE clerk_alert = 1
        AND assigned_clerk_id = %s
    """, (session["user_id"],))
    alerts = cursor.fetchone()['alerts']

    cursor.close()
    conn.close()

    return render_template(
        'clerk_dashboard.html',
        total=total,
        pending=pending,
        processing=processing,
        alerts=alerts,
        clerk_name=clerk_name
    )
@app.route('/view_applications')
def view_applications():

    if "user_id" not in session or session["role"] != "clerk":
        return redirect(url_for("login"))

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
    SELECT * FROM nsp_applications
    WHERE assigned_clerk_id = %s
    ORDER BY fraud_flag DESC, risk_score DESC, submitted_at DESC
""", (session["user_id"],))

    applications = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template('view_applications.html', applications=applications)


@app.route('/application/<int:id>')
def view_application_detail(id):

    if "user_id" not in session or session["role"] != "clerk":
        return redirect(url_for("login"))

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT * FROM nsp_applications WHERE id=%s", (id,))
    application = cursor.fetchone()

    cursor.close()
    conn.close()

    if not application:
        return "Application not found"

    return render_template("application_detail.html", app=application)

@app.route('/ai_alerts')
def ai_alerts():

    if "user_id" not in session or session["role"] != "clerk":
        return redirect(url_for("login"))
    

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
    SELECT * FROM nsp_applications
    WHERE risk_score IS NOT NULL
    AND assigned_clerk_id = %s
    ORDER BY risk_score DESC
""", (session["user_id"],))

    alerts = cursor.fetchall()
    for app in alerts:
        if app['risk_score'] < 40:
            app['risk_class'] = "low"
        elif app['risk_score'] < 75:
            app['risk_class'] = "medium"
        else:
            app['risk_class'] = "high"
    cursor.close()
    conn.close()

    return render_template("ai_alerts.html", alerts=alerts)

@app.route('/update_application_status/<int:id>/<string:action>')
def update_application_status(id, action):

    if "user_id" not in session or session["role"] != "clerk":
        return redirect(url_for("login"))

    conn = get_db_connection()
    cursor = conn.cursor()

    new_status = "Approved" if action == "approve" else "Rejected"

    cursor.execute("""
        UPDATE nsp_applications
        SET status=%s
        WHERE id=%s AND assigned_clerk_id=%s
    """, (new_status, id, session["user_id"]))

    conn.commit()
    cursor.close()
    conn.close()

    return redirect(url_for('process_applications'))
@app.route('/process_applications')
def process_applications():

    if "user_id" not in session or session["role"] != "clerk":
        return redirect(url_for("login"))

    conn = get_db_connection()

    if conn is None:
        return "Database connection failed"

    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT * FROM nsp_applications
        WHERE status='Pending Clerk Review'
        AND assigned_clerk_id = %s
        ORDER BY submitted_at DESC
    """, (session["user_id"],))

    applications = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template("process_applications.html", applications=applications)

@app.route("/supervisor_dashboard")
def supervisor_dashboard():

    if "user_id" not in session or session["role"] != "supervisor":
        return redirect(url_for("login"))

    return render_template("supervisor_dashboard.html")

# =====================================================
@app.route('/reports')
def reports():

    if "user_id" not in session or session["role"] != "clerk":
        return redirect(url_for("login"))

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
    SELECT COUNT(*) AS total 
    FROM nsp_applications
    WHERE assigned_clerk_id = %s
""", (session["user_id"],))
    total = cursor.fetchone()['total']

    cursor.execute("SELECT COUNT(*) AS approved FROM nsp_applications WHERE status='Approved'")
    approved = cursor.fetchone()['approved']

    cursor.execute("SELECT COUNT(*) AS rejected FROM nsp_applications WHERE status='Rejected'")
    rejected = cursor.fetchone()['rejected']

    cursor.close()
    conn.close()

    return render_template("reports.html", total=total, approved=approved, rejected=rejected)
# ================= NSP SCHEME ========================
# =====================================================

@app.route("/nsp")
def nsp_scheme():
    if "user_id" not in session or session["role"] != "citizen":
        return redirect(url_for("login"))
    return render_template("nsp_scheme.html")

@app.route("/nsp-application")
def nsp_application():
    if "user_id" not in session or session["role"] != "citizen":
        return redirect(url_for("login"))

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT * FROM nsp_applications
        WHERE user_id = %s
    """, (session["user_id"],))

    existing = cursor.fetchone()

    cursor.close()
    conn.close()

    if existing:
        return "You have already applied for NSP."

    return render_template("nsp_application.html")
# ================= FILE UPLOAD SETUP =================
UPLOAD_FOLDER = "uploads"
if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

def save_file(file, application_id, suffix):
    if file and file.filename != "":
        filename = secure_filename(f"{application_id}_{suffix}_{file.filename}")
        filepath = os.path.join(UPLOAD_FOLDER, filename)
        file.save(filepath)
        return filepath
    return None

# ================= SUBMIT NSP =================
import re
import os
from datetime import datetime
from werkzeug.utils import secure_filename

ALLOWED_EXTENSIONS = {"pdf", "jpg", "jpeg", "png"}
UPLOAD_FOLDER = "uploads"
app.config["UPLOAD_FOLDER"] = "uploads/"
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 30 * 1024 * 1024


def allowed_file(filename):
    return "." in filename and \
           filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def validate_mobile(mobile):
    return re.fullmatch(r"[6-9]\d{9}", mobile)


def validate_aadhaar(aadhaar):
    return re.fullmatch(r"\d{12}", aadhaar)


def validate_ifsc(ifsc):
    return re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", ifsc)


@app.route("/submit-nsp", methods=["POST"])
def submit_nsp():
    if "user_id" not in session or session["role"] != "citizen":
        return redirect(url_for("login"))

    application_id = generate_application_id()
    form = request.form

    # ================= FIELD VALIDATION =================
    mobile = form.get("mobile", "").strip()
    aadhaar = form.get("aadhaar", "").strip()
    ifsc = form.get("ifsc", "").strip().upper()
    percentage = form.get("percentage", "0")
    income = form.get("income", "0")

    if not validate_mobile(mobile):
        return "Invalid Mobile Number (must be 10 digits starting 6-9)"
    if not validate_aadhaar(aadhaar):
        return "Invalid Aadhaar Number (must be 12 digits)"
    if not validate_ifsc(ifsc):
        return "Invalid IFSC Code format"

    try:
        percentage = float(percentage)
        income = float(income)
    except ValueError:
        return "Percentage and Income must be numeric"

    # ================= FILE VALIDATION =================
    # Mandatory documents except income proof
    required_files = {
        "marksheet": "Marksheet",
        "bonafide_certificate": "Bonafide Certificate",
        "bank_passbook": "Bank Passbook"
    }

    saved_files = {}

    for field, label in required_files.items():
        file = request.files.get(field)
        if not file or file.filename == "":
            return f"{label} is required"
        if not allowed_file(file.filename):
            return f"{label} must be PDF/JPG/PNG"

        filename = secure_filename(f"{application_id}_{field}_{file.filename}")
        filepath = os.path.join(app.config["UPLOAD_FOLDER"], filename)
        file.save(filepath)
        saved_files[field] = filepath

    # ================= Income Proof (Income Certificate OR Salary Slip) =================
    income_cert_file = request.files.get("income_certificate")
    salary_slip_file = request.files.get("salary_slip")

    if (not income_cert_file or income_cert_file.filename == "") and (not salary_slip_file or salary_slip_file.filename == ""):
        return "Income proof is required (Income Certificate or Salary Slip)"

    if income_cert_file and income_cert_file.filename != "":
        if not allowed_file(income_cert_file.filename):
            return "Income Certificate must be PDF/JPG/PNG"
        filename = secure_filename(f"{application_id}_income_certificate_{income_cert_file.filename}")
        filepath = os.path.join(app.config["UPLOAD_FOLDER"], filename)
        income_cert_file.save(filepath)
        saved_files["income_certificate"] = filepath

    if salary_slip_file and salary_slip_file.filename != "":
        if not allowed_file(salary_slip_file.filename):
            return "Salary Slip must be PDF/JPG/PNG"
        filename = secure_filename(f"{application_id}_salary_slip_{salary_slip_file.filename}")
        filepath = os.path.join(app.config["UPLOAD_FOLDER"], filename)
        salary_slip_file.save(filepath)
        saved_files["salary_slip"] = filepath

    # ================= Mandatory Caste Certificate =================
    caste_file = request.files.get("caste_certificate")
    if not caste_file or caste_file.filename == "":
        return "Caste Certificate is required"
    if not allowed_file(caste_file.filename):
        return "Caste Certificate must be PDF/JPG/PNG"

    filename = secure_filename(f"{application_id}_caste_{caste_file.filename}")
    caste_path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
    caste_file.save(caste_path)

    # ================= DATABASE INSERT =================
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("""
    SELECT u.id, COUNT(a.id) as workload
    FROM users u
    LEFT JOIN nsp_applications a 
        ON u.id = a.assigned_clerk_id
    WHERE u.role='clerk' AND u.status='active'
    GROUP BY u.id
    ORDER BY workload ASC
    LIMIT 1
""")

        clerk = cursor.fetchone()
        assigned_clerk_id = clerk["id"]
        # ================= AUTO ASSIGN CLERK =================
        cursor.execute("""
        SELECT id FROM users 
    WHERE role='clerk' AND status='active'
""")
        clerks = cursor.fetchall()

        if not clerks:
            return "No active clerk available."

# Simple random assignment
        assigned_clerk_id = random.choice(clerks)["id"]

        cursor.execute("""
            INSERT INTO nsp_applications (
                application_id, user_id,
                applicant_name, dob, gender, category, religion,
                mobile, email, aadhaar,
                institution, course, year, roll_number, percentage,
                parent_name, income,
                bank_name, account_number, ifsc,
                scheme_type,
                income_certificate, marksheet,
                bonafide_certificate, bank_passbook, caste_certificate,
                status, submitted_at,
                       assigned_clerk_id
            )
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                    %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        """, (
            application_id,
            session["user_id"],
            form.get("applicant_name"),
            form.get("dob"),
            form.get("gender"),
            form.get("category"),
            form.get("religion"),
            mobile,
            form.get("email"),
            aadhaar,
            form.get("institution"),
            form.get("course"),
            form.get("year"),
            form.get("roll_number"),
            percentage,
            form.get("parent_name"),
            income,
            form.get("bank_name"),
            form.get("account_number"),
            ifsc,
            form.get("scheme_type"),
            saved_files.get("income_certificate") or saved_files.get("salary_slip"),
            saved_files["marksheet"],
            saved_files["bonafide_certificate"],
            saved_files["bank_passbook"],
            caste_path,
            "Pending Clerk Review",
            datetime.now(),
            assigned_clerk_id
        ))

        conn.commit()

        # ================= FRAUD ENGINE =================
        cursor.execute(
            "SELECT * FROM nsp_applications WHERE application_id=%s",
            (application_id,)
        )
        application_data = cursor.fetchone()

        document_paths = {
    "income_certificate": saved_files.get("income_certificate"),
    "salary_slip": saved_files.get("salary_slip"),
    "marksheet": saved_files["marksheet"],
    "bonafide_certificate": saved_files["bonafide_certificate"],
    "bank_passbook": saved_files["bank_passbook"],
    "caste_certificate": caste_path
}

# Remove None values
        document_paths = {k: v for k, v in document_paths.items() if v is not None}
        risk_score, fraud_flag, fraud_reason = evaluate_application(application_data, document_paths)
        alert_value = 1 if fraud_flag in ["Suspicious", "Fraud"] else 0

        cursor.execute("""
            UPDATE nsp_applications
            SET risk_score=%s,
                fraud_flag=%s,
                fraud_reason=%s,
                clerk_alert=%s
            WHERE application_id=%s
        """, (
            risk_score,
            fraud_flag,
            fraud_reason,
            alert_value,
            application_id
        ))

        conn.commit()
        cursor.close()
        conn.close()

        return redirect(url_for("nsp_success", application_id=application_id))

    except mysql.connector.Error as err:
        conn.rollback()
        return f"Database Error: {err}"

# ================= SUCCESS PAGE =================
@app.route("/nsp-success/<application_id>")
def nsp_success(application_id):
    if "user_id" not in session:
        return redirect(url_for("login"))
    return render_template("nsp_success.html", application_id=application_id)


@app.route("/manage-users", methods=["GET", "POST"])
def manage_users():

    if "role" not in session or session["role"] not in ["admin", "supervisor"]:
        return redirect(url_for("login"))

    search = request.args.get("search", "")
    role_filter = request.args.get("role", "")
    status_filter = request.args.get("status", "")

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    query = "SELECT * FROM users WHERE 1=1"
    params = []

    if search:
        query += " AND (name LIKE %s OR email LIKE %s)"
        params.extend([f"%{search}%", f"%{search}%"])

    if role_filter:
        query += " AND role = %s"
        params.append(role_filter)

    if status_filter:
        query += " AND status = %s"
        params.append(status_filter)

    query += " ORDER BY created_at DESC"

    cursor.execute(query, tuple(params))
    users = cursor.fetchall()

    # ✅ Stats (not filtered)
    cursor.execute("""
    SELECT 
        COUNT(*) AS total,
        SUM(role='supervisor') AS supervisors,
        SUM(role='clerk') AS clerks,
        SUM(role='citizen') AS citizens,
        SUM(status='active') AS active_users
    FROM users
""")
    stats = cursor.fetchone()

# Prevent None values
    for key in stats:
        if stats[key] is None:
            stats[key] = 0

    cursor.close()
    conn.close()

    return render_template(
        "manage_users.html",
        users=users,
        stats=stats,
        search=search,
        role_filter=role_filter,
        status_filter=status_filter
    )
@app.route("/delete-user", methods=["POST"])
def delete_user():

    if "role" not in session or session["role"] not in ["admin", "supervisor"]:
        return redirect(url_for("login"))

    user_id = request.form.get("user_id")

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("DELETE FROM users WHERE id = %s", (user_id,))

    conn.commit()   # 🚨 THIS IS REQUIRED
    cursor.close()
    conn.close()

    flash("User deleted successfully.")
    return redirect(url_for("manage_users"))
@app.route("/toggle-status", methods=["POST"])
def toggle_status():

    if "role" not in session or session["role"] not in ["admin", "supervisor"]:
        return redirect(url_for("login"))

    user_id = request.form.get("user_id")

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Get current status
    cursor.execute("SELECT status FROM users WHERE id = %s", (user_id,))
    user = cursor.fetchone()

    if user:
        new_status = "inactive" if user["status"] == "active" else "active"

        cursor.execute(
            "UPDATE users SET status = %s WHERE id = %s",
            (new_status, user_id)
        )

        conn.commit()   # 🚨 REQUIRED

    cursor.close()
    conn.close()

    flash("User status updated.")
    return redirect(url_for("manage_users"))

@app.route("/clerk-analytics")
def clerk_analytics():

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT * FROM clerk_metrics")
    clerks = cursor.fetchall()

    # Example system average
    cursor.execute("""
        SELECT AVG(TIMESTAMPDIFF(MINUTE, submitted_at, review_time))
        FROM applications
        WHERE review_time IS NOT NULL
    """)
    system_avg = cursor.fetchone().values()

    results = []

    for clerk in clerks:
        deviation_score = abs(clerk["avg_processing_time"] - system_avg)

        risk_score = (
            deviation_score * 0.4
        )

        clerk["risk_score"] = risk_score
        results.append(clerk)

    return render_template("clerk_analytics.html", clerks=results)
@app.route("/clerks")
def clerk_list():

    if "user_id" not in session or session["role"] != "supervisor":
        return redirect(url_for("login"))

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT id, name
        FROM users
        WHERE role='clerk' AND status='active'
    """)

    clerks = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template("clerk_list.html", clerks=clerks)
@app.route("/supervisor-analytics")
def supervisor_analytics():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT * FROM clerk_metrics")
    clerks = cursor.fetchall()

    cursor.execute("""
        SELECT AVG(TIMESTAMPDIFF(MINUTE, submitted_at, review_time)) AS avg_time
        FROM applications
        WHERE review_time IS NOT NULL
    """)
    system_avg = cursor.fetchone()["avg_time"]

    results = []

    for clerk in clerks:
        deviation = abs(clerk["avg_processing_time"] - system_avg)

        risk_score = (
            deviation * 0.4 +
            clerk["total_processed"] * 0.1
        )

        if risk_score > 50:
            level = "high"
        elif risk_score > 25:
            level = "moderate"
        else:
            level = "normal"

        # 🔴 UPDATE DATABASE
        cursor.execute("""
            UPDATE users
            SET risk_score = %s,
                risk_level = %s
            WHERE id = %s
        """, (risk_score, level, clerk["clerk_id"]))

        clerk["risk_score"] = round(risk_score, 2)
        clerk["risk_level"] = level

        results.append(clerk)

    conn.commit()

    return render_template(
        "supervisor_analytics.html",
        clerks=results
    )
@app.route("/system-reports")
def system_reports():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # ---- TOTAL APPLICATIONS ----
    cursor.execute("SELECT COUNT(*) AS total_apps FROM applications")
    total_apps = cursor.fetchone()["total_apps"]

    # ---- QUEUE VIOLATIONS ----
    cursor.execute("""
        SELECT COUNT(*) AS queue_violations
        FROM applications a1
        JOIN applications a2 
            ON a1.clerk_id = a2.clerk_id
        WHERE 
            a1.submitted_at < a2.submitted_at
            AND a1.review_time > a2.review_time
    """)
    queue_violations = cursor.fetchone()["queue_violations"]

    # ---- DELAYED APPLICATIONS (>48h) ----
    cursor.execute("""
        SELECT COUNT(*) AS delayed_count
        FROM applications
        WHERE status IN ('pending','processing')
        AND TIMESTAMPDIFF(HOUR, submitted_at, NOW()) > 48
    """)
    delayed_count = cursor.fetchone()["delayed_count"]

    # ---- AVERAGE PROCESSING TIME ----
    cursor.execute("""
        SELECT AVG(TIMESTAMPDIFF(MINUTE, submitted_at, review_time)) AS avg_time
        FROM applications
        WHERE review_time IS NOT NULL
    """)
    avg_time = cursor.fetchone()["avg_time"] or 0

    # ---- SUSPICIOUS COUNT ----
    cursor.execute("""
        SELECT COUNT(*) AS suspicious_count
        FROM applications
        WHERE ai_flag IN ('suspicious','fraud')
    """)
    suspicious = cursor.fetchone()["suspicious_count"]

    # ---- CLERK METRICS ----
    cursor.execute("SELECT * FROM clerk_metrics")
    clerks = cursor.fetchall()

    results = []

    for clerk in clerks:
        deviation = abs((clerk["avg_processing_time"] or 0) - avg_time)

        risk_score = deviation * 0.4 + clerk["total_processed"] * 0.1

        if risk_score > 50:
            level = "high"
        elif risk_score > 25:
            level = "moderate"
        else:
            level = "normal"

        clerk["deviation"] = round(deviation, 2)
        clerk["risk_score"] = round(risk_score, 2)
        clerk["risk_level"] = level

        results.append(clerk)

    return render_template(
        "system_reports.html",
        total_apps=total_apps,
        avg_time=round(avg_time,2),
        suspicious=suspicious,
        delayed_count=delayed_count,
        queue_violations=queue_violations,
        clerks=results
    )
# ================= RUN =================
if __name__ == "__main__":
    app.run(debug=True)
