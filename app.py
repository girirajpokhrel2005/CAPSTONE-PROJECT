
import sqlite3
import json
import time
import secrets
import hashlib
import hmac
import os

from dotenv import load_dotenv
load_dotenv()

from pathlib import Path
from flask import (
    Flask, request, jsonify, render_template,
    redirect, url_for, session, abort
)
from urllib.request import urlopen, Request
from urllib.parse import urlencode
from werkzeug.utils import secure_filename

app = Flask(__name__)

app.secret_key = os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    MAX_CONTENT_LENGTH=8 * 1024 * 1024
)

BASE = Path(__file__).parent
UPLOAD_DIR = BASE / "static" / "uploads" / "rooms"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}

DB = Path(os.environ.get("NAPS_DB_PATH", str(BASE / "naps.db")))


def db():
    connection = sqlite3.connect(DB, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    return connection


def password(p, salt=None):
    salt = salt or secrets.token_hex(16)

    hashed = hashlib.pbkdf2_hmac(
        "sha256",
        p.encode(),
        salt.encode(),
        300000
    ).hex()

    return salt + ":" + hashed


def init():
    with db() as connection:

        connection.executescript(
            (BASE / "schema.sql").read_text()
        )

        columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(rooms)"
            )
        }

        if "image" not in columns:
            connection.execute(
                "ALTER TABLE rooms ADD COLUMN image TEXT NOT NULL DEFAULT ''"
            )

        connection.executemany(
            "INSERT OR IGNORE INTO rules VALUES(?,?,?)",
            [
                ("T1", 0, 0),
                ("T2", 0, 0),
                ("T3", 0, 0)
            ]
        )

        email = os.getenv("ADMIN_EMAIL", "").strip().lower()
        pwd = os.getenv("ADMIN_PASSWORD", "")

        if email and len(pwd) >= 12:
            connection.execute(
                """
                INSERT OR IGNORE INTO users(email,name,hash,role)
                VALUES(?,?,?,?)
                """,
                (
                    email,
                    "Accommodation administrator",
                    password(pwd),
                    "admin"
                )
            )


def expire(connection):
    connection.execute(
        """
        UPDATE bookings
        SET status='expired'
        WHERE status='held' AND expires<=?
        """,
        (time.time(),)
    )


def count(connection, term, room=None):

    query = """
        SELECT count(*)
        FROM bookings
        WHERE term=?
        AND (
            status='confirmed'
            OR (status='held' AND expires>?)
        )
    """

    args = [term, time.time()]

    if room is not None:
        query += " AND room_id=?"
        args.append(room)

    return connection.execute(
        query, args
    ).fetchone()[0]


def log(connection, message):
    connection.execute(
        "INSERT INTO audit(message,created) VALUES(?,?)",
        (message, time.time())
    )


def notify(connection, user_id, message):
    connection.execute(
        """
        INSERT INTO notifications(user_id,message,created)
        VALUES(?,?,?)
        """,
        (user_id, message, time.time())
    )


class Handler:

    def send(self, data, status=200):
        return jsonify(data), status

    def user(self, connection):
        return connection.execute(
            """
            SELECT id,email,name,role
            FROM users
            WHERE id=?
            """,
            (session.get("uid"),)
        ).fetchone()

    def do_GET(self):

        with db() as connection:

            user = self.user(connection)

            if not user:

                rules = [
                    dict(row)
                    for row in connection.execute(
                        "SELECT * FROM rules"
                    )
                ]

                rooms = [
                    dict(row)
                    for row in connection.execute(
                        "SELECT * FROM rooms"
                    )
                ]

                for rule in rules:
                    rule["used"] = count(
                        connection, rule["term"]
                    )

                for room in rooms:
                    room["used"] = {
                        item["term"]: count(
                            connection,
                            item["term"],
                            room["id"]
                        )
                        for item in rules
                    }

                return self.send({
                    "user": None,
                    "rooms": rooms,
                    "rules": rules,
                    "bookings": [],
                    "notes": [],
                    "audit": []
                })

            expire(connection)

            rules = [
                dict(row)
                for row in connection.execute(
                    "SELECT * FROM rules"
                )
            ]

            rooms = [
                dict(row)
                for row in connection.execute(
                    "SELECT * FROM rooms"
                )
            ]

            for rule in rules:
                rule["used"] = count(
                    connection, rule["term"]
                )

            for room in rooms:
                room["used"] = {
                    item["term"]: count(
                        connection,
                        item["term"],
                        room["id"]
                    )
                    for item in rules
                }

            query = """
                SELECT b.*,r.name room,r.price,u.name student
                FROM bookings b
                JOIN rooms r ON r.id=b.room_id
                JOIN users u ON u.id=b.user_id
            """

            args = []

            if user["role"] == "student":
                query += " WHERE b.user_id=?"
                args = [user["id"]]

            bookings = [
                dict(row)
                for row in connection.execute(
                    query + " ORDER BY b.id DESC",
                    args
                )
            ]

            notes = [
                dict(row)
                for row in connection.execute(
                    """
                    SELECT message,created
                    FROM notifications
                    WHERE user_id=?
                    ORDER BY id DESC
                    """,
                    (user["id"],)
                )
            ]

            audit = []

            if user["role"] == "admin":
                audit = [
                    dict(row)
                    for row in connection.execute(
                        "SELECT * FROM audit ORDER BY id DESC LIMIT 30"
                    )
                ]

            return self.send({
                "user": dict(user),
                "rooms": rooms,
                "rules": rules,
                "bookings": bookings,
                "notes": notes,
                "audit": audit
            })

    def do_POST(self):

        try:

            data = request.get_json() or {}
            action = request.view_args["action"]

            with db() as connection:

                if (
                    request.headers.get("Origin")
                    and request.headers["Origin"]
                    != request.host_url.rstrip("/")
                ):
                    return self.send(
                        {"error": "Invalid origin"}, 403
                    )

                if action == "register":

                    name = data.get("name", "").strip()
                    email = data.get("email", "").strip().lower()
                    pw = data.get("password", "")

                    if not name or "@" not in email or len(pw) < 12:
                        raise ValueError(
                            "Enter a name, valid email and password of at least 12 characters"
                        )

                    try:
                        connection.execute(
                            """
                            INSERT INTO users(email,name,hash,role)
                            VALUES(?,?,?,?)
                            """,
                            (
                                email,
                                name,
                                password(pw),
                                "student"
                            )
                        )

                    except sqlite3.IntegrityError:
                        raise ValueError("Email already registered")

                    return self.send({"ok": True})

                if action == "login":

                    user = connection.execute(
                        "SELECT * FROM users WHERE email=?",
                        (
                            data.get("email", "").strip().lower(),
                        )
                    ).fetchone()

                    if (
                        not user
                        or not hmac.compare_digest(
                            user["hash"],
                            password(
                                data.get("password", ""),
                                user["hash"].split(":")[0]
                            )
                        )
                    ):
                        return self.send(
                            {"error": "Incorrect email or password"},
                            401
                        )

                    expected = data.get("portal")

                    if (
                        expected not in ("student", "admin")
                        or (
                            expected == "student"
                            and user["role"] != "student"
                        )
                        or (
                            expected == "admin"
                            and user["role"] not in ("admin", "staff")
                        )
                    ):
                        return self.send(
                            {"error": "Use the correct student or staff sign-in page"},
                            403
                        )

                    session.clear()
                    session["uid"] = user["id"]

                    return self.send({
                        "ok": True,
                        "role": user["role"]
                    })

                if action == "logout":
                    session.clear()
                    return self.send({"ok": True})

                user = self.user(connection)

                if not user:
                    return self.send(
                        {"error": "Please sign in"}, 401
                    )

                connection.execute("BEGIN IMMEDIATE")
                expire(connection)

                # STUDENT BOOKING
                if action == "hold" and user["role"] == "student":

                    term = data["term"]

                    room = connection.execute(
                        "SELECT * FROM rooms WHERE id=?",
                        (data["room"],)
                    ).fetchone()

                    rule = connection.execute(
                        "SELECT * FROM rules WHERE term=?",
                        (term,)
                    ).fetchone()

                    if not room or not rule or not rule["enabled"]:
                        raise ValueError(
                            "Booking period is closed or room not found"
                        )

                    existing = connection.execute(
                        """
                        SELECT 1 FROM bookings
                        WHERE user_id=? AND term=?
                        AND status IN ('held','confirmed')
                        """,
                        (user["id"], term)
                    ).fetchone()

                    if existing:
                        raise ValueError(
                            "You already have an active booking this trimester"
                        )

                    if count(connection, term) >= rule["capacity"]:
                        raise ValueError(f"{term} capacity is full")

                    if count(connection, term, room["id"]) >= room["capacity"]:
                        raise ValueError("Room is full")

                    ref = "NAPS-" + secrets.token_hex(4).upper()

                    connection.execute(
                        """
                        INSERT INTO bookings
                        (user_id,room_id,term,status,expires,ref)
                        VALUES(?,?,?,?,?,?)
                        """,
                        (
                            user["id"],
                            room["id"],
                            term,
                            "held",
                            time.time() + 900,
                            ref
                        )
                    )

                    log(connection, "Hold created " + ref)

                # CANCEL BOOKING
                elif action == "cancel":

                    booking = connection.execute(
                        """
                        SELECT *
                        FROM bookings
                        WHERE id=?
                        """,
                        (data["id"],)
                    ).fetchone()

                    if (
                        not booking
                        or (
                            booking["user_id"] != user["id"]
                            and user["role"] not in ("admin", "staff")
                        )
                    ):
                        raise ValueError("Booking not found")

                    if booking["status"] not in ("held", "confirmed"):
                        raise ValueError("Booking is not active")

                    connection.execute(
                        "UPDATE bookings SET status='cancelled' WHERE id=?",
                        (booking["id"],)
                    )

                    notify(
                        connection,
                        booking["user_id"],
                        "Booking cancelled: " + booking["ref"]
                    )

                    log(connection, "Cancelled " + booking["ref"])

                # EDIT ROOM
                elif action == "edit-room" and user["role"] in ("admin", "staff"):

                    room_id = int(data["id"])
                    name = data["name"].strip()
                    location = data["location"].strip()
                    room_type = data["type"]
                    price = int(data["price"])
                    capacity = int(data["capacity"])

                    if (
                        not name
                        or not location
                        or room_type not in (
                            "Private room",
                            "Shared room",
                            "Studio"
                        )
                        or price < 1
                        or capacity < 1
                    ):
                        raise ValueError("Check room details")

                    for term in ("T1", "T2", "T3"):
                        if capacity < count(connection, term, room_id):
                            raise ValueError(
                                "Capacity cannot be below active bookings"
                            )

                    existing = connection.execute(
                        "SELECT id FROM rooms WHERE id=?",
                        (room_id,)
                    ).fetchone()

                    if not existing:
                        raise ValueError("Room not found")

                    connection.execute(
                        """
                        UPDATE rooms
                        SET name=?,location=?,type=?,price=?,capacity=?
                        WHERE id=?
                        """,
                        (
                            name,
                            location,
                            room_type,
                            price,
                            capacity,
                            room_id
                        )
                    )

                    log(connection, "Room updated: " + name)

                # DELETE ROOM
                elif action == "delete-room" and user["role"] in ("admin", "staff"):

                    room_id = int(data["id"])

                    existing = connection.execute(
                        "SELECT id FROM rooms WHERE id=?",
                        (room_id,)
                    ).fetchone()

                    if not existing:
                        raise ValueError("Room not found")

                    history = connection.execute(
                        "SELECT 1 FROM bookings WHERE room_id=? LIMIT 1",
                        (room_id,)
                    ).fetchone()

                    if history:
                        raise ValueError(
                            "This room has booking history and cannot be deleted. Set its capacity to zero instead."
                        )

                    connection.execute(
                        "DELETE FROM rooms WHERE id=?",
                        (room_id,)
                    )

                    log(connection, f"Room {room_id} deleted")

                # TRIMESTER RULE
                elif action == "rule" and user["role"] == "admin":

                    capacity = int(data["capacity"])
                    term = data["term"]
                    enabled = int(bool(data["enabled"]))

                    if (
                        term not in ("T1", "T2", "T3")
                        or capacity < 0
                        or capacity > 10000
                        or capacity < count(connection, term)
                    ):
                        raise ValueError(
                            "Capacity cannot be below active bookings"
                        )

                    connection.execute(
                        """
                        UPDATE rules
                        SET capacity=?,enabled=?
                        WHERE term=?
                        """,
                        (capacity, enabled, term)
                    )

                    log(connection, f"{term} rule updated")

                # ADD ROOM
                elif action == "add-room" and user["role"] in ("admin", "staff"):

                    name = data["name"].strip()
                    location = data["location"].strip()
                    room_type = data["type"]
                    price = int(data["price"])
                    capacity = int(data["capacity"])

                    if (
                        not name
                        or not location
                        or room_type not in (
                            "Private room",
                            "Shared room",
                            "Studio"
                        )
                        or price < 1
                        or capacity < 1
                    ):
                        raise ValueError("Check room details")

                    connection.execute(
                        """
                        INSERT INTO rooms
                        (name,location,type,price,capacity)
                        VALUES(?,?,?,?,?)
                        """,
                        (
                            name,
                            location,
                            room_type,
                            price,
                            capacity
                        )
                    )

                    log(connection, "Room added: " + name)

                # UPDATE CAPACITY
                elif action == "room" and user["role"] in ("admin", "staff"):

                    capacity = int(data["capacity"])
                    room_id = int(data["id"])

                    if (
                        capacity < 0
                        or capacity > 1000
                        or any(
                            capacity < count(connection, term, room_id)
                            for term in ("T1", "T2", "T3")
                        )
                    ):
                        raise ValueError(
                            "Capacity cannot be below active bookings"
                        )

                    connection.execute(
                        "UPDATE rooms SET capacity=? WHERE id=?",
                        (capacity, room_id)
                    )

                    log(connection, f"Room {room_id} capacity updated")

                else:
                    return self.send(
                        {"error": "Action not allowed"}, 403
                    )

            return self.send({"ok": True})

        except (ValueError, KeyError, TypeError) as error:
            return self.send({"error": str(error)}, 400)

        except Exception as error:
            print(error)
            return self.send({"error": "Server error"}, 500)


# ==========================================
# IMAGE UPLOAD
# ==========================================

def allowed_image(filename):

    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower()
        in ALLOWED_IMAGE_EXTENSIONS
    )


@app.post("/api/rooms/<int:room_id>/image")
def upload_room_image(room_id):

    if not session.get("uid"):
        return jsonify(error="Please sign in"), 401

    if (
        request.headers.get("Origin")
        and request.headers["Origin"] != request.host_url.rstrip("/")
    ):
        return jsonify(error="Invalid origin"), 403

    with db() as connection:

        user = Handler().user(connection)

        if not user or user["role"] not in ("admin", "staff"):
            return jsonify(error="Staff access required"), 403

        room = connection.execute(
            "SELECT id,image FROM rooms WHERE id=?",
            (room_id,)
        ).fetchone()

        if not room:
            return jsonify(error="Room not found"), 404

        file = request.files.get("image")

        if not file or not file.filename:
            return jsonify(error="Choose an image first"), 400

        if not allowed_image(file.filename):
            return jsonify(
                error="Use JPG, JPEG, PNG or WEBP format"
            ), 400

        extension = secure_filename(
            file.filename
        ).rsplit(".", 1)[1].lower()

        filename = (
            f"room-{room_id}-{secrets.token_hex(8)}.{extension}"
        )

        file.save(UPLOAD_DIR / filename)

        old_image = room["image"]

        connection.execute(
            "UPDATE rooms SET image=? WHERE id=?",
            (filename, room_id)
        )

        log(
            connection,
            f"Room image updated for room {room_id}"
        )

        if old_image:

            old_path = UPLOAD_DIR / Path(old_image).name

            if old_path.exists() and old_path.is_file():
                try:
                    old_path.unlink()
                except OSError:
                    pass

    return jsonify({
        "ok": True,
        "image": url_for(
            "static",
            filename="uploads/rooms/" + filename
        )
    })


# ==========================================
# WEBSITE PAGES
# ==========================================

@app.get("/")
def home():
    return render_template("index.html", page="home")


def current_user():
    with db() as connection:
        return Handler().user(connection)


@app.get("/student/login")
def student_login():
    return render_template("auth.html", page="student-login")


@app.get("/student/register")
def student_register():
    return render_template("auth.html", page="student-register")


@app.get("/admin/login")
def admin_login():
    return render_template("auth.html", page="admin-login")


@app.get("/student/dashboard")
def student_dashboard():

    user = current_user()

    if not user:
        return redirect(url_for("student_login"))

    if user["role"] != "student":
        abort(403)

    return render_template(
        "dashboard.html",
        page="student-dashboard",
        user=user
    )


@app.get("/admin/dashboard")
def admin_dashboard():

    user = current_user()

    if not user:
        return redirect(url_for("admin_login"))

    if user["role"] not in ("admin", "staff"):
        abort(403)

    return render_template(
        "dashboard.html",
        page="admin-dashboard",
        user=user
    )


@app.get("/api/state")
def state():
    return Handler().do_GET()


@app.post("/api/<action>")
def action(action):
    return Handler().do_POST()


# ==========================================
# DATABASE INITIALISATION
# ==========================================

init()


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=8000,
        debug=True
    )
