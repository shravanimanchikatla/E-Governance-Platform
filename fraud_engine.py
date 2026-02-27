import mysql.connector
from datetime import date
import pdfplumber
from PIL import Image
import pytesseract
import os
import pytesseract
import re
import pdfplumber
from PIL import Image
import pytesseract
import os

# Make sure pytesseract knows the path to tesseract.exe
pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


# Extract text from a PDF file
def extract_text_from_pdf(pdf_path):
    text = ""
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                text += page.extract_text() + "\n"
    except:
        pass
    return text

# Extract text from an image file
def extract_text_from_image(image_path):
    try:
        img = Image.open(image_path)
        text = pytesseract.image_to_string(img)
        return text
    except:
        return ""


# Unified function for any document
def extract_text_from_document(file_path):
    ext = os.path.splitext(file_path)[1].lower()
    if ext in [".pdf"]:
        return extract_text_from_pdf(file_path)
    elif ext in [".jpg", ".jpeg", ".png"]:
        return extract_text_from_image(file_path)
    else:
        return ""
pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
# ================= DATABASE =================
def get_db_connection():
    return mysql.connector.connect(
        host="localhost",
        user="root",
        password="Shravani@2006",
        database="e_govt"
    )

# ================= AGE CALCULATOR =================
def calculate_age(dob):
    today = date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))

# ================= FEATURE EXTRACTION =================
def extract_features(app):
    return {
        "percentage": float(app.get("percentage", 0) or 0),
        "prev_percentage": float(app.get("prev_percentage", 0) or 0),
        "attendance": float(app.get("attendance", 0) or 0),
        "income": float(app.get("income", 0) or 0),
        "aadhaar": app.get("aadhaar"),
        "account_number": app.get("account_number"),
        "mobile": app.get("mobile"),
        "guardian_mobile": app.get("guardian_mobile"),
        "siblings": int(app.get("siblings", 0) or 0),
        "siblings_sch": int(app.get("siblings_scholarship", 0) or 0),
        "scheme": app.get("scheme_type"),
        "course_fee": float(app.get("course_fee", 0) or 0),
        "entrance_rank": app.get("entrance_rank"),
        "dob": app.get("dob"),
        "ifsc": app.get("ifsc")
    }

# ================= FRAUD MODEL =================
def predict_risk(features):

    score = 0
    reasons = []

    conn = get_db_connection()
    cursor = conn.cursor()

    # =====================================================
    # 1️⃣ IDENTITY MISUSE RULES
    # =====================================================

    cursor.execute("SELECT COUNT(*) FROM nsp_applications WHERE aadhaar=%s",
                   (features["aadhaar"],))
    if cursor.fetchone()[0] > 1:
        score += 50
        reasons.append("Duplicate Aadhaar")

    cursor.execute("SELECT COUNT(*) FROM nsp_applications WHERE account_number=%s",
                   (features["account_number"],))
    if cursor.fetchone()[0] > 1:
        score += 40
        reasons.append("Bank account reused")

    cursor.execute("SELECT COUNT(*) FROM nsp_applications WHERE mobile=%s",
                   (features["mobile"],))
    if cursor.fetchone()[0] > 2:
        score += 25
        reasons.append("Mobile number reused")

    if features["mobile"] == features["guardian_mobile"]:
        score += 10
        reasons.append("Guardian mobile same as applicant")

    # =====================================================
    # 2️⃣ INCOME MISUSE RULES
    # =====================================================

    income = features["income"]

    if income > 350000:
        score += 40
        reasons.append("Income exceeds eligibility")

    if 330000 <= income <= 350000:
        score += 20
        reasons.append("Income near threshold")

    if income < 10000 and features["course_fee"] > 100000:
        score += 30
        reasons.append("Low income but high course fee")

    if income == 0:
        score += 10
        reasons.append("Income reported as zero")

    # =====================================================
    # 3️⃣ ACADEMIC ANOMALY RULES
    # =====================================================

    percentage = features["percentage"]
    prev = features["prev_percentage"]

    if percentage < 40:
        score += 20
        reasons.append("Very low marks")

    if percentage > 98:
        score += 15
        reasons.append("Extremely high marks")

    if prev and percentage - prev > 40:
        score += 30
        reasons.append("Sudden jump in marks")

    if features["attendance"] and features["attendance"] < 40:
        score += 20
        reasons.append("Low attendance")

    # =====================================================
    # 4️⃣ FAMILY MISUSE RULES
    # =====================================================

    if features["siblings_sch"] > features["siblings"]:
        score += 35
        reasons.append("Invalid sibling scholarship count")

    if features["siblings"] >= 5:
        score += 5
        reasons.append("High sibling count (manual verification)")

    # =====================================================
    # 5️⃣ SCHEME SPECIFIC RULES
    # =====================================================

    scheme = features["scheme"]

    if scheme == "Pre-Matric":
        if features["dob"]:
            age = calculate_age(features["dob"])
            if age > 18:
                score += 40
                reasons.append("Age exceeds Pre-Matric limit")

    if scheme == "Merit-cum-Means":
        if not features["entrance_rank"]:
            score += 30
            reasons.append("Missing entrance rank")

        elif int(features["entrance_rank"]) > 100000:
            score += 25
            reasons.append("Very poor entrance rank")

    # =====================================================
    # 6️⃣ BANKING RISK RULES
    # =====================================================

    if not features["ifsc"] or len(features["ifsc"]) != 11:
        score += 15
        reasons.append("Invalid IFSC format")

    if features["account_number"] and len(features["account_number"]) < 9:
        score += 10
        reasons.append("Invalid account number length")

    # =====================================================
    # 7️⃣ BEHAVIORAL / MINOR MISUSE RULES
    # =====================================================

    if percentage == 100:
        score += 5
        reasons.append("Perfect score – verify authenticity")

    if income % 10000 == 0:
        score += 3
        reasons.append("Rounded income value")

    if features["course_fee"] == 0:
        score += 5
        reasons.append("Course fee reported zero")

    # =====================================================
    # FINALIZE
    # =====================================================

    if score > 100:
        score = 100

    cursor.close()
    conn.close()

    return score, reasons

# ================= CLASSIFICATION =================
def classify_risk(score):
    if score >= 75:
        return "Fraud"
    elif score >= 40:
        return "Suspicious"
    else:
        return "Low"

# ================= MAIN PIPELINE =================
def evaluate_application(app, document_paths=None):
    """
    app: dict from DB / form data
    document_paths: dict of uploaded file paths, e.g.,
    {"income_certificate": "...", "marksheet": "...", ...}
    """
    features = extract_features(app)

    # Step 1: Extract text from documents
    extracted_data = {}
    if document_paths:
        for key, path in document_paths.items():
            text = extract_text_from_document(path)
            extracted_data[key] = text.lower()  # lowercase for easy comparison

    # Step 2: Document vs form checks
    fraud_reasons = []

    # --- Income Certificate ---
    income_text = extracted_data.get("income_certificate", "")
    try:
        income_from_doc = float(re.search(r"\d+", income_text.replace(",", ""))[0])
        if abs(income_from_doc - features["income"]) > 1000:  # tolerance
            fraud_reasons.append("Income mismatch with document")
    except:
        fraud_reasons.append("Income not found in document")

    if features["aadhaar"] not in income_text:
        fraud_reasons.append("Aadhaar not found in income certificate")

    # --- Marksheet ---
    marks_text = extracted_data.get("marksheet", "")
    try:
        marks_from_doc = float(re.search(r"\d{1,3}(\.\d+)?", marks_text)[0])
        if abs(marks_from_doc - features["percentage"]) > 5:
            fraud_reasons.append("Marks mismatch with marksheet")
    except:
        fraud_reasons.append("Marks not found in marksheet")

    # --- Bonafide Certificate ---
    bonafide_text = extracted_data.get("bonafide_certificate", "")
    if features.get("institution", "").lower() not in bonafide_text:
        fraud_reasons.append("Institution mismatch in bonafide certificate")

    if features.get("applicant_name", "").lower() not in bonafide_text:
        fraud_reasons.append("Applicant name mismatch in bonafide certificate")

    # --- Bank Passbook ---
    bank_text = extracted_data.get("bank_passbook", "")
    if features.get("account_number") not in bank_text:
        fraud_reasons.append("Bank account number mismatch")
    if features.get("ifsc", "").lower() not in bank_text:
        fraud_reasons.append("IFSC code mismatch")
    

    # --- Caste Certificate (optional) ---
    caste_text = extracted_data.get("caste_certificate", "")
    if features.get("category") and features["category"].lower() not in caste_text:
        fraud_reasons.append("Category/caste mismatch in caste certificate")

    # Step 3: Original fraud rules
    risk_score, original_reasons = predict_risk(features)

    # Merge document fraud reasons
    reasons = original_reasons + fraud_reasons

    # Step 4: Adjust score based on document mismatches
    risk_score += 10 * len(fraud_reasons)
    if risk_score > 100:
        risk_score = 100

    fraud_flag = classify_risk(risk_score)
    fraud_reason = ", ".join(reasons) if reasons else "No major risk indicators"

    return risk_score, fraud_flag, fraud_reason
# ------------------ Extract Text from Image ------------------
def extract_text_from_image(file_path):
    image = Image.open(file_path)
    text = pytesseract.image_to_string(image)
    return text

# ------------------ General Document Extractor ------------------
def extract_text_from_document(file_path):
    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".pdf":
        return extract_text_from_pdf(file_path)
    elif ext in [".jpg", ".jpeg", ".png"]:
        return extract_text_from_image(file_path)
    else:
        return ""