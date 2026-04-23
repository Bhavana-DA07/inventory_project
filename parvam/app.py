import csv
import io
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime
from functools import wraps

from flask import (
    Flask,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash


BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DATABASE = os.path.join(BASE_DIR, "leaves.db")

app = Flask(__name__)
app.config["SECRET_KEY"] = "leave-management-secret-key"
app.config["DATABASE"] = DATABASE


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_exception):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def parse_json_field(raw_value):
    if not raw_value:
        return {}
    try:
        return json.loads(raw_value)
    except json.JSONDecodeError:
        return {}


def dump_json_field(data):
    return json.dumps(data, indent=2, sort_keys=True)


def compute_days(start_date, end_date):
    start = datetime.strptime(start_date, "%Y-%m-%d").date()
    end = datetime.strptime(end_date, "%Y-%m-%d").date()
    if end < start:
        raise ValueError("End date cannot be earlier than start date.")
    return (end - start).days + 1


def sync_employee_balance(db, employee_id):
    employee = db.execute(
        "SELECT leave_balance, leave_json FROM employees WHERE id = ?",
        (employee_id,),
    ).fetchone()
    if not employee:
        return

    leave_json = parse_json_field(employee["leave_json"])
    used_total = sum(int(item.get("used", 0)) for item in leave_json.values())
    remaining = max(int(employee["leave_balance"]) - used_total, 0)
    db.execute(
        "UPDATE employees SET leave_json = ?, leave_balance = ? WHERE id = ?",
        (dump_json_field(leave_json), remaining, employee_id),
    )


def rebuild_employee_leave_json(db, employee_id):
    employee = db.execute(
        "SELECT id, name, annual_leave_total, leave_json FROM employees WHERE id = ?",
        (employee_id,),
    ).fetchone()
    if not employee:
        return

    approved_leaves = db.execute(
        """
        SELECT id, leave_type, start_date, end_date, days, status
        FROM leaves
        WHERE emp_id = ? AND status = 'Approved'
        ORDER BY id
        """,
        (employee_id,),
    ).fetchall()

    leave_json = {}
    used_total = 0
    for index, leave in enumerate(approved_leaves, start=1):
        used_total += int(leave["days"])
        leave_json[f"f{index}"] = {
            "name": employee["name"],
            "total_leaves": int(employee["annual_leave_total"]),
            "used": used_total,
            "remaining": max(int(employee["annual_leave_total"]) - used_total, 0),
            "leave_type": leave["leave_type"],
            "start": leave["start_date"],
            "end": leave["end_date"],
            "days": int(leave["days"]),
            "status": leave["status"],
            "leave_id": leave["id"],
        }

    remaining = max(int(employee["annual_leave_total"]) - used_total, 0)
    db.execute(
        "UPDATE employees SET leave_json = ?, leave_balance = ? WHERE id = ?",
        (dump_json_field(leave_json), remaining, employee_id),
    )


def seed_data(db):
    employees_count = db.execute("SELECT COUNT(*) AS total FROM employees").fetchone()["total"]
    if employees_count:
        return

    users = [
        ("Admin User", "admin@office.local", generate_password_hash("admin123"), "admin", 30, 30),
        ("Aditya", "aditya@office.local", generate_password_hash("employee123"), "employee", 20, 20),
        ("Maya", "maya@office.local", generate_password_hash("employee123"), "employee", 18, 18),
    ]
    db.executemany(
        """
        INSERT INTO employees (name, email, password, role, leave_balance, annual_leave_total, leave_json)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [(name, email, password, role, leave_balance, annual_leave_total, dump_json_field({})) for name, email, password, role, leave_balance, annual_leave_total in users],
    )
    db.commit()


def init_db():
    schema = """
    CREATE TABLE IF NOT EXISTS employees (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT NOT NULL UNIQUE,
        password TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('admin', 'employee')),
        leave_balance INTEGER NOT NULL DEFAULT 20,
        annual_leave_total INTEGER NOT NULL DEFAULT 20,
        leave_json TEXT NOT NULL DEFAULT '{}'
    );

    CREATE TABLE IF NOT EXISTS leaves (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        emp_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        total_leaves INTEGER NOT NULL,
        used INTEGER NOT NULL,
        remaining INTEGER NOT NULL,
        leave_type TEXT NOT NULL,
        start_date TEXT NOT NULL,
        end_date TEXT NOT NULL,
        days INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'Pending',
        FOREIGN KEY(emp_id) REFERENCES employees(id)
    );
    """
    with closing(sqlite3.connect(app.config["DATABASE"])) as db:
        db.row_factory = sqlite3.Row
        db.executescript(schema)

        employee_columns = {
            row[1] for row in db.execute("PRAGMA table_info(employees)").fetchall()
        }
        if "annual_leave_total" not in employee_columns:
            db.execute("ALTER TABLE employees ADD COLUMN annual_leave_total INTEGER NOT NULL DEFAULT 20")
        if "leave_json" not in employee_columns:
            db.execute("ALTER TABLE employees ADD COLUMN leave_json TEXT NOT NULL DEFAULT '{}'")

        seed_data(db)
        db.commit()


def login_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped_view


def role_required(role):
    def decorator(view):
        @wraps(view)
        def wrapped_view(*args, **kwargs):
            user = current_user()
            if not user or user["role"] != role:
                flash("You do not have access to that page.", "error")
                return redirect(url_for("home_router"))
            return view(*args, **kwargs)

        return wrapped_view

    return decorator


def current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    return get_db().execute("SELECT * FROM employees WHERE id = ?", (user_id,)).fetchone()


@app.context_processor
def inject_user():
    return {"current_user": current_user()}


@app.route("/")
def index():
    return redirect(url_for("home_router"))


@app.route("/home")
def home_router():
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    if user["role"] == "admin":
        return redirect(url_for("dashboard"))
    return redirect(url_for("apply_leave"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = get_db().execute(
            "SELECT * FROM employees WHERE email = ? OR name = ?",
            (username, username),
        ).fetchone()
        if not user or not check_password_hash(user["password"], password):
            flash("Invalid username or password.", "error")
            return render_template("login.html")

        session.clear()
        session["user_id"] = user["id"]
        session["role"] = user["role"]
        flash(f"Welcome back, {user['name']}!", "success")
        return redirect(url_for("home_router"))
    return render_template("login.html")


@app.post("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
@role_required("admin")
def dashboard():
    db = get_db()
    stats = {
        "employee_count": db.execute(
            "SELECT COUNT(*) AS total FROM employees WHERE role = 'employee'"
        ).fetchone()["total"],
        "pending_count": db.execute(
            "SELECT COUNT(*) AS total FROM leaves WHERE status = 'Pending'"
        ).fetchone()["total"],
        "approved_count": db.execute(
            "SELECT COUNT(*) AS total FROM leaves WHERE status = 'Approved'"
        ).fetchone()["total"],
        "rejected_count": db.execute(
            "SELECT COUNT(*) AS total FROM leaves WHERE status = 'Rejected'"
        ).fetchone()["total"],
    }
    recent_leaves = db.execute(
        """
        SELECT l.*, e.email
        FROM leaves l
        JOIN employees e ON e.id = l.emp_id
        ORDER BY l.id DESC
        LIMIT 5
        """
    ).fetchall()
    employees = db.execute(
        """
        SELECT id, name, email, leave_balance, annual_leave_total, leave_json
        FROM employees
        WHERE role = 'employee'
        ORDER BY name
        """
    ).fetchall()
    return render_template("dashboard.html", stats=stats, recent_leaves=recent_leaves, employees=employees)


@app.route("/apply", methods=["GET", "POST"])
@login_required
@role_required("employee")
def apply_leave():
    db = get_db()
    user = current_user()
    if request.method == "POST":
        leave_type = request.form.get("leave_type", "").strip()
        start_date = request.form.get("start_date", "")
        end_date = request.form.get("end_date", "")
        if not leave_type or not start_date or not end_date:
            flash("Please fill in all leave details.", "error")
            return redirect(url_for("apply_leave"))

        try:
            days = compute_days(start_date, end_date)
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("apply_leave"))

        if days > int(user["leave_balance"]):
            flash("Insufficient Balance", "error")
            return redirect(url_for("apply_leave"))

        used = int(user["annual_leave_total"]) - int(user["leave_balance"])
        remaining = int(user["leave_balance"])
        db.execute(
            """
            INSERT INTO leaves (
                emp_id, name, total_leaves, used, remaining, leave_type, start_date, end_date, days, status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'Pending')
            """,
            (
                user["id"],
                user["name"],
                int(user["annual_leave_total"]),
                used,
                remaining,
                leave_type,
                start_date,
                end_date,
                days,
            ),
        )
        db.commit()
        flash("Leave request submitted.", "success")
        return redirect(url_for("my_leaves"))

    return render_template("apply.html", user=user)


@app.route("/my-leaves")
@login_required
@role_required("employee")
def my_leaves():
    leaves = get_db().execute(
        "SELECT * FROM leaves WHERE emp_id = ? ORDER BY id DESC",
        (current_user()["id"],),
    ).fetchall()
    return render_template("my_leaves.html", leaves=leaves)


@app.route("/leaves")
@login_required
@role_required("admin")
def leaves():
    all_leaves = get_db().execute(
        """
        SELECT l.*, e.email
        FROM leaves l
        JOIN employees e ON e.id = l.emp_id
        ORDER BY
            CASE l.status
                WHEN 'Pending' THEN 1
                WHEN 'Approved' THEN 2
                ELSE 3
            END,
            l.start_date DESC
        """
    ).fetchall()
    return render_template("leaves.html", leaves=all_leaves)


@app.post("/approve/<int:leave_id>")
@login_required
@role_required("admin")
def approve_leave(leave_id):
    db = get_db()
    leave = db.execute("SELECT * FROM leaves WHERE id = ?", (leave_id,)).fetchone()
    if not leave:
        flash("Leave request not found.", "error")
        return redirect(url_for("leaves"))
    if leave["status"] != "Pending":
        flash("Only pending requests can be approved.", "error")
        return redirect(url_for("leaves"))

    employee = db.execute("SELECT * FROM employees WHERE id = ?", (leave["emp_id"],)).fetchone()
    if not employee:
        flash("Employee record missing.", "error")
        return redirect(url_for("leaves"))
    if int(leave["days"]) > int(employee["leave_balance"]):
        flash("Approval blocked: employee no longer has enough balance.", "error")
        return redirect(url_for("leaves"))

    new_balance = int(employee["leave_balance"]) - int(leave["days"])
    new_used = int(employee["annual_leave_total"]) - new_balance
    db.execute("UPDATE employees SET leave_balance = ? WHERE id = ?", (new_balance, employee["id"]))
    db.execute(
        "UPDATE leaves SET status = 'Approved', used = ?, remaining = ? WHERE id = ?",
        (new_used, new_balance, leave_id),
    )
    db.commit()
    rebuild_employee_leave_json(db, employee["id"])
    db.commit()
    flash("Leave approved and balance updated.", "success")
    return redirect(url_for("leaves"))


@app.post("/reject/<int:leave_id>")
@login_required
@role_required("admin")
def reject_leave(leave_id):
    db = get_db()
    leave = db.execute("SELECT * FROM leaves WHERE id = ?", (leave_id,)).fetchone()
    if not leave:
        flash("Leave request not found.", "error")
        return redirect(url_for("leaves"))
    db.execute("UPDATE leaves SET status = 'Rejected' WHERE id = ?", (leave_id,))
    db.commit()
    flash("Leave rejected.", "success")
    return redirect(url_for("leaves"))


@app.route("/employees", methods=["GET", "POST"])
@login_required
@role_required("admin")
def employees():
    db = get_db()
    if request.method == "POST":
        action = request.form.get("action", "create")
        if action == "import_csv":
            upload = request.files.get("csv_file")
            if not upload or not upload.filename:
                flash("Choose a CSV file to import.", "error")
                return redirect(url_for("employees"))
            content = upload.stream.read().decode("utf-8")
            reader = csv.DictReader(io.StringIO(content))
            imported = 0
            for row in reader:
                if not row.get("email"):
                    continue
                name = row.get("name", "").strip()
                email = row.get("email", "").strip().lower()
                role = row.get("role", "employee").strip().lower() or "employee"
                annual_leave_total = int(row.get("annual_leave_total", row.get("leave_balance", 20)) or 20)
                password = generate_password_hash(row.get("password", "changeme123"))
                db.execute(
                    """
                    INSERT INTO employees (name, email, password, role, leave_balance, annual_leave_total, leave_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(email) DO UPDATE SET
                        name = excluded.name,
                        role = excluded.role,
                        annual_leave_total = excluded.annual_leave_total,
                        leave_balance = MIN(employees.leave_balance, excluded.annual_leave_total)
                    """,
                    (
                        name,
                        email,
                        password,
                        role if role in {"admin", "employee"} else "employee",
                        annual_leave_total,
                        annual_leave_total,
                        dump_json_field({}),
                    ),
                )
                imported += 1
            db.commit()
            flash(f"Imported {imported} employee records.", "success")
            return redirect(url_for("employees"))

        employee_id = request.form.get("employee_id")
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        role = request.form.get("role", "employee").strip().lower()
        annual_leave_total = int(request.form.get("annual_leave_total", 20) or 20)
        password = request.form.get("password", "").strip()

        if not name or not email:
            flash("Name and email are required.", "error")
            return redirect(url_for("employees"))

        if action == "update" and employee_id:
            employee = db.execute("SELECT * FROM employees WHERE id = ?", (employee_id,)).fetchone()
            if not employee:
                flash("Employee not found.", "error")
                return redirect(url_for("employees"))
            used_days = int(employee["annual_leave_total"]) - int(employee["leave_balance"])
            leave_balance = max(annual_leave_total - used_days, 0)
            if password:
                db.execute(
                    """
                    UPDATE employees
                    SET name = ?, email = ?, role = ?, password = ?, annual_leave_total = ?, leave_balance = ?
                    WHERE id = ?
                    """,
                    (name, email, role, generate_password_hash(password), annual_leave_total, leave_balance, employee_id),
                )
            else:
                db.execute(
                    """
                    UPDATE employees
                    SET name = ?, email = ?, role = ?, annual_leave_total = ?, leave_balance = ?
                    WHERE id = ?
                    """,
                    (name, email, role, annual_leave_total, leave_balance, employee_id),
                )
            db.commit()
            rebuild_employee_leave_json(db, int(employee_id))
            db.commit()
            flash("Employee updated.", "success")
        else:
            if not password:
                password = "changeme123"
            db.execute(
                """
                INSERT INTO employees (name, email, password, role, leave_balance, annual_leave_total, leave_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    name,
                    email,
                    generate_password_hash(password),
                    role,
                    annual_leave_total,
                    annual_leave_total,
                    dump_json_field({}),
                ),
            )
            db.commit()
            flash("Employee added.", "success")
        return redirect(url_for("employees"))

    employee_rows = db.execute(
        "SELECT * FROM employees ORDER BY role, name"
    ).fetchall()
    employee_json = {
        row["id"]: {
            "id": row["id"],
            "name": row["name"],
            "email": row["email"],
            "role": row["role"],
            "annual_leave_total": row["annual_leave_total"],
        }
        for row in employee_rows
    }
    return render_template("employees.html", employees=employee_rows, employee_json=employee_json)


@app.get("/employees/export")
@login_required
@role_required("admin")
def export_employees():
    rows = get_db().execute(
        "SELECT id, name, email, role, annual_leave_total, leave_balance FROM employees ORDER BY id"
    ).fetchall()
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(["id", "name", "email", "role", "annual_leave_total", "leave_balance"])
    for row in rows:
        writer.writerow(
            [
                row["id"],
                row["name"],
                row["email"],
                row["role"],
                row["annual_leave_total"],
                row["leave_balance"],
            ]
        )
    output = io.BytesIO(stream.getvalue().encode("utf-8"))
    output.seek(0)
    return send_file(output, mimetype="text/csv", as_attachment=True, download_name="employees.csv")


@app.post("/employees/delete/<int:employee_id>")
@login_required
@role_required("admin")
def delete_employee(employee_id):
    db = get_db()
    employee = db.execute("SELECT * FROM employees WHERE id = ?", (employee_id,)).fetchone()
    if not employee:
        flash("Employee not found.", "error")
        return redirect(url_for("employees"))
    if employee["role"] == "admin":
        flash("Admin records cannot be deleted from the UI.", "error")
        return redirect(url_for("employees"))

    db.execute("DELETE FROM leaves WHERE emp_id = ?", (employee_id,))
    db.execute("DELETE FROM employees WHERE id = ?", (employee_id,))
    db.commit()
    flash("Employee deleted.", "success")
    return redirect(url_for("employees"))


@app.post("/delete/<int:leave_id>")
@login_required
def delete_leave(leave_id):
    db = get_db()
    leave = db.execute("SELECT * FROM leaves WHERE id = ?", (leave_id,)).fetchone()
    user = current_user()
    if not leave:
        flash("Leave record not found.", "error")
        return redirect(url_for("home_router"))

    if user["role"] != "admin" and leave["emp_id"] != user["id"]:
        flash("You do not have permission to delete that record.", "error")
        return redirect(url_for("home_router"))

    db.execute("DELETE FROM leaves WHERE id = ?", (leave_id,))
    db.commit()
    rebuild_employee_leave_json(db, leave["emp_id"])
    db.commit()
    flash("Leave record deleted and leave JSON refreshed.", "success")
    return redirect(url_for("leaves" if user["role"] == "admin" else "my_leaves"))


@app.template_filter("status_class")
def status_class_filter(status):
    mapping = {
        "Pending": "status-pending",
        "Approved": "status-approved",
        "Rejected": "status-rejected",
    }
    return mapping.get(status, "")


init_db()


if __name__ == "__main__":
    app.run(debug=True)
