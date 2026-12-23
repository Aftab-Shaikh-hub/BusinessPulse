"""Category: TF-IDF + Naive Bayes. Priority: keyword rules."""
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.naive_bayes import MultinomialNB
from sklearn.pipeline import make_pipeline

TRAINING = {
    "IT": [
        "computer not working", "laptop is very slow", "internet is down",
        "wifi not connecting", "cannot login to email", "password reset needed",
        "printer not printing", "software crashes again and again",
        "monitor screen is black", "server error in application",
    ],
    "HR": [
        "leave request not approved", "attendance marked wrong",
        "problem with my colleague behaviour", "need experience letter",
        "shift timing issue", "holiday list not shared", "id card not issued",
        "training not provided", "manager is rude to team", "joining documents pending",
    ],
    "Maintenance": [
        "ac is not cooling", "fan not working", "water leakage in washroom",
        "broken chair", "light bulb fused", "door lock is damaged",
        "office is not cleaned", "lift stopped working",
        "drinking water cooler broken", "electric switch sparking",
    ],
    "Finance": [
        "salary not credited", "reimbursement pending", "wrong tax deduction",
        "payslip not received", "bonus amount incorrect", "invoice payment delayed",
        "travel expense not paid", "pf amount mismatch",
        "advance payment request", "overtime payment missing",
    ],
}

DEPARTMENTS = list(TRAINING)
HIGH = ["urgent", "immediately", "fire", "spark", "shock", "down", "leak",
        "not working", "stopped", "salary not", "emergency"]
LOW = ["request", "suggestion", "letter", "holiday", "whenever"]

_texts = [t for items in TRAINING.values() for t in items]
_labels = [dept for dept, items in TRAINING.items() for _ in items]
_model = make_pipeline(TfidfVectorizer(ngram_range=(1, 2)), MultinomialNB(alpha=0.3))
_model.fit(_texts, _labels)


def classify(text):
    text = text.lower()
    category = _model.predict([text])[0]
    if any(word in text for word in HIGH):
        priority = "High"
    elif any(word in text for word in LOW):
        priority = "Low"
    else:
        priority = "Medium"
    return category, priority
