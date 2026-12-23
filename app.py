import os
import secrets
from collections import Counter
from datetime import date, datetime, timedelta

from flask import Flask, abort, flash, redirect, render_template, request, session, url_for
from flask_login import (LoginManager, current_user, login_required,
                         login_user, logout_user)
from werkzeug.security import check_password_hash, generate_password_hash

from ai import DEPARTMENTS, classify
from models import Complaint, Department, Notification, Task, User, db

STATUSES = ["Open", "In Progress", "Resolved"]
PRIORITIES = ["Low", "Medium", "High"]
ROLES = ["employee", "manager", "admin"]
SLA_DAYS = {"High": 1, "Medium": 3, "Low": 7}

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///businesspulse.db"
db.init_app(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


@app.before_request
def csrf_check():
    if request.method == "POST":
        token = session.get("csrf")
        if not token or request.form.get("csrf") != token:
            abort(400)


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token


def add_user(name, email, password, role="employee", department=""):
    db.session.add(User(name=name, email=email, role=role, department=department,
                        password=generate_password_hash(password)))


def is_staff_for(c):
    """Admin, ya complaint wale department ka member."""
    return current_user.role == "admin" or current_user.department == c.category


def visible_complaints():
    query = Complaint.query
    if current_user.role != "admin":
        query = query.filter(db.or_(Complaint.user_id == current_user.id,
                                    Complaint.category == current_user.department))
    return query.order_by(Complaint.created.desc())


def departments():
    return [d.name for d in Department.query.order_by(Department.name)]


def notify(users, message):
    for u in users:
        db.session.add(Notification(user_id=u.id, message=message[:200]))


def team(category):
    return User.query.filter(db.or_(User.role == "admin",
                                    User.department == category)).all()


def escalate():
    """Workflow automation: overdue complaint High priority ban jati hai."""
    for c in Complaint.query.filter_by(escalated=False).all():
        if c.overdue:
            c.priority, c.escalated = "High", True
            notify(team(c.category), f"Overdue: {c.title}")
    db.session.commit()


@app.route("/notifications")
@login_required
def notifications():
    query = Notification.query.filter_by(user_id=current_user.id)
    items = query.order_by(Notification.id.desc()).limit(50).all()
    page = render_template("notifications.html", items=items)
    for n in items:
        n.read = True
    db.session.commit()
    return page


@app.route("/notifications/count")
@login_required
def unread():
    return {"count": Notification.query.filter_by(user_id=current_user.id, read=False).count()}


@app.route("/tasks", methods=["GET", "POST"])
@login_required
def tasks():
    boss = current_user.role in ("admin", "manager")
    people = User.query
    if current_user.role != "admin":
        people = people.filter_by(department=current_user.department)
    people = people.all() if boss and (current_user.role == "admin" or current_user.department) else []
    if request.method == "POST":
        task_id = request.form.get("task_id", type=int)
        if task_id:
            t = db.get_or_404(Task, task_id)
            if t.user_id != current_user.id and t.user not in people:
                abort(403)
            t.done = True
        else:
            user = db.session.get(User, request.form.get("user_id", type=int))
            title = request.form.get("title", "").strip()
            if user not in people or not title:
                abort(403)
            due = request.form.get("due")
            db.session.add(Task(title=title, user_id=user.id,
                                due=date.fromisoformat(due) if due else None))
            notify([user], f"New task: {title}")
        db.session.commit()
        return redirect(url_for("tasks"))
    ids = [u.id for u in people] + [current_user.id]
    items = Task.query.filter(Task.user_id.in_(ids)).order_by(Task.done, Task.due).all()
    return render_template("tasks.html", items=items, people=people)


@app.route("/departments", methods=["POST"])
@login_required
def add_department():
    if current_user.role != "admin":
        abort(403)
    name = request.form.get("name", "").strip()[:40]
    if name and name not in departments():
        db.session.add(Department(name=name))
        db.session.commit()
    return redirect(url_for("users"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form["name"].strip()
        email = request.form["email"].strip().lower()
        password = request.form["password"]
        if not name or not email or len(password) < 6:
            flash("Saare fields bharo. Password kam se kam 6 characters.")
        elif User.query.filter_by(email=email).first():
            flash("Ye email already registered hai.")
        else:
            add_user(name, email, password)
            db.session.commit()
            flash("Account ban gaya. Ab login karo.")
            return redirect(url_for("login"))
    return render_template("auth.html", register=True)


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = User.query.filter_by(email=request.form["email"].strip().lower()).first()
        if user and check_password_hash(user.password, request.form["password"]):
            login_user(user)
            return redirect(url_for("dashboard"))
        flash("Email ya password galat hai.")
    return render_template("auth.html", register=False)


@app.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))


@app.route("/")
@login_required
def dashboard():
    escalate()
    items = visible_complaints().all()
    stats = {
        "Total": len(items),
        "Pending": sum(c.status != "Resolved" for c in items),
        "Resolved": sum(c.status == "Resolved" for c in items),
        "Overdue": sum(c.overdue for c in items),
    }
    by_category = Counter(c.category for c in items)
    days = [(c.resolved_at - c.created).total_seconds() / 86400 for c in items if c.resolved_at]
    stats["Avg days to resolve"] = round(sum(days) / len(days), 1) if days else "-"
    solved = Counter(c.category for c in items if c.status == "Resolved")
    return render_template("dashboard.html", items=items, stats=stats,
                           by_category=by_category, solved=solved)


@app.route("/new", methods=["GET", "POST"])
@login_required
def new_complaint():
    if request.method == "POST":
        title = request.form["title"].strip()
        description = request.form["description"].strip()
        if title and description:
            category, priority = classify(f"{title} {description}")
            db.session.add(Complaint(
                title=title, description=description, category=category,
                priority=priority, user_id=current_user.id,
                deadline=date.today() + timedelta(days=SLA_DAYS[priority])))
            notify(team(category), f"New complaint: {title}")
            db.session.commit()
            flash(f"Complaint submit ho gayi: {category}, {priority} priority.")
            return redirect(url_for("dashboard"))
        flash("Title aur description dono likho.")
    return render_template("new.html")


@app.route("/complaint/<int:cid>", methods=["GET", "POST"])
@login_required
def complaint(cid):
    c = db.get_or_404(Complaint, cid)
    if not (is_staff_for(c) or c.user_id == current_user.id):
        abort(403)
    if request.method == "POST":
        if not is_staff_for(c):
            abort(403)
        status = request.form.get("status")
        if status in STATUSES:
            c.status = status
        if current_user.role in ("admin", "manager"):
            category = request.form.get("category")
            priority = request.form.get("priority")
            if category in departments():
                c.category = category
            if priority in PRIORITIES:
                c.priority = priority
            try:
                c.deadline = date.fromisoformat(request.form.get("deadline", ""))
            except ValueError:
                pass
        if c.status == "Resolved":
            c.resolved_at = c.resolved_at or datetime.now()
        else:
            c.resolved_at = None
        notify([c.user], f"{c.title}: {c.status}")
        db.session.commit()
        flash("Changes save ho gaye.")
        return redirect(url_for("dashboard"))
    return render_template("complaint.html", c=c, staff=is_staff_for(c),
                           statuses=STATUSES, priorities=PRIORITIES,
                           departments=departments())


@app.route("/users", methods=["GET", "POST"])
@login_required
def users():
    if current_user.role != "admin":
        abort(403)
    if request.method == "POST":
        user = db.get_or_404(User, request.form.get("user_id", type=int))
        role = request.form.get("role")
        department = request.form.get("department", "")
        if user.id != current_user.id and role in ROLES and department in departments() + [""]:
            user.role, user.department = role, department
            db.session.commit()
            flash(f"{user.name} update ho gaya.")
        return redirect(url_for("users"))
    return render_template("users.html", users=User.query.all(), roles=ROLES,
                           departments=departments())


with app.app_context():
    db.create_all()
    if not Department.query.first():
        db.session.add_all([Department(name=n) for n in DEPARTMENTS])
        db.session.commit()
    if not User.query.first():
        secret = os.environ.get("ADMIN_PASSWORD")
        add_user("Admin", "admin@bp.local", secret or "admin123", "admin")
        if not secret:  # demo users sirf local testing ke liye
            add_user("IT Manager", "manager@bp.local", "manager123", "manager", "IT")
            add_user("Employee", "employee@bp.local", "emp123", "employee", "IT")
        db.session.commit()

if __name__ == "__main__":
    app.run(debug=False)
