import contextlib
import datetime
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
from typing import Any, Dict, Iterator, List, Optional

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR", BASE_DIR)
os.makedirs(DATA_DIR, exist_ok=True)
DB_PATH = os.path.join(DATA_DIR, "ganyan_ai.db")

DEFAULT_WEIGHTS = {
    "form": 25,
    "jockey": 17,
    "best_time": 17,
    "fitness": 14,
    "hp": 12,
    "weight": 10,
    "market": 5,
}


@contextlib.contextmanager
def _get_conn() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db() -> None:
    with _get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                display_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                recovery_hash TEXT DEFAULT '',
                bio TEXT DEFAULT '',
                weights_json TEXT NOT NULL,
                risk_pref TEXT DEFAULT 'dengeli',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS password_resets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                code_hash TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                used INTEGER DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS saved_coupons (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                city TEXT NOT NULL,
                race_date TEXT NOT NULL,
                title TEXT NOT NULL,
                risk_profile TEXT NOT NULL,
                combinations INTEGER NOT NULL,
                estimated_cost_tl REAL NOT NULL,
                legs_json TEXT NOT NULL,
                note TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS favorite_horses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                horse_name TEXT NOT NULL COLLATE NOCASE,
                at_id TEXT DEFAULT '',
                jockey TEXT DEFAULT '',
                note TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                UNIQUE(user_id, horse_name),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            """
        )
        # Safe migration for existing databases
        cols = [r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()]
        if "recovery_hash" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN recovery_hash TEXT DEFAULT ''")


def _normalize_recovery(ans: str) -> str:
    return (ans or "").strip().lower()


def smtp_configured() -> bool:
    return bool(os.environ.get("SMTP_HOST") and os.environ.get("SMTP_USER") and os.environ.get("SMTP_PASS"))


def _hash_password(password: str, salt: Optional[str] = None) -> str:
    if not salt:
        salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"{salt}${dk.hex()}"


def _verify_password(password: str, stored_hash: str) -> bool:
    if "$" not in stored_hash:
        return False
    salt, _ = stored_hash.split("$", 1)
    candidate = _hash_password(password, salt)
    return hmac.compare_digest(candidate, stored_hash)


def _now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _format_user(row: sqlite3.Row) -> Dict[str, Any]:
    try:
        weights = json.loads(row["weights_json"])
    except Exception:
        weights = dict(DEFAULT_WEIGHTS)
    rec_hash = row["recovery_hash"] if "recovery_hash" in row.keys() else ""
    return {
        "id": row["id"],
        "username": row["username"],
        "email": row["email"],
        "display_name": row["display_name"],
        "bio": row["bio"] or "",
        "weights": weights,
        "risk_pref": row["risk_pref"] or "dengeli",
        "has_recovery": bool(rec_hash),
        "created_at": row["created_at"],
    }


def create_session(conn: sqlite3.Connection, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.datetime.now(datetime.timezone.utc)
    expires = (now + datetime.timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        "INSERT INTO sessions (token, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
        (token, user_id, expires, now.strftime("%Y-%m-%d %H:%M:%S")),
    )
    return token


def register_user(
    username: str,
    email: str,
    password: str,
    display_name: str = "",
    recovery_answer: str = "",
) -> Dict[str, Any]:
    username = (username or "").strip()
    email = (email or "").strip().lower()
    display_name = (display_name or "").strip() or username
    rec_norm = _normalize_recovery(recovery_answer)

    if len(username) < 3:
        raise ValueError("Kullanıcı adı en az 3 karakter olmalıdır.")
    if "@" not in email or "." not in email:
        raise ValueError("Geçerli bir e-posta adresi girin.")
    if len(password or "") < 6:
        raise ValueError("Şifre en az 6 karakter olmalıdır.")
    if len(rec_norm) < 2:
        raise ValueError("Şifre kurtarma kelimesi en az 2 karakter olmalıdır.")

    pw_hash = _hash_password(password)
    rec_hash = _hash_password(rec_norm)
    now = _now_iso()
    weights_str = json.dumps(DEFAULT_WEIGHTS)

    with _get_conn() as conn:
        existing = conn.execute(
            "SELECT id FROM users WHERE username = ? OR email = ?",
            (username, email),
        ).fetchone()
        if existing:
            raise ValueError("Bu kullanıcı adı veya e-posta zaten kayıtlı.")

        cur = conn.execute(
            """
            INSERT INTO users (username, email, display_name, password_hash, recovery_hash, bio, weights_json, risk_pref, created_at)
            VALUES (?, ?, ?, ?, ?, '', ?, 'dengeli', ?)
            """,
            (username, email, display_name, pw_hash, rec_hash, weights_str, now),
        )
        user_id = int(cur.lastrowid)
        token = create_session(conn, user_id)
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return {"token": token, "user": _format_user(row)}


def login_user(identifier: str, password: str) -> Dict[str, Any]:
    ident = (identifier or "").strip()
    if not ident or not password:
        raise ValueError("Kullanıcı adı/e-posta ve şifre gereklidir.")

    with _get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE username = ? OR email = ?",
            (ident, ident.lower()),
        ).fetchone()
        if not row or not _verify_password(password, row["password_hash"]):
            raise ValueError("Kullanıcı adı/e-posta veya şifre hatalı.")

        token = create_session(conn, int(row["id"]))
        return {"token": token, "user": _format_user(row)}


def get_user_by_token(token: Optional[str]) -> Optional[Dict[str, Any]]:
    if not token:
        return None
    now = _now_iso()
    with _get_conn() as conn:
        row = conn.execute(
            """
            SELECT u.* FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token = ? AND s.expires_at > ?
            """,
            (token, now),
        ).fetchone()
        return _format_user(row) if row else None


def logout_token(token: Optional[str]) -> None:
    if not token:
        return
    with _get_conn() as conn:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))


def update_profile(
    user_id: int,
    display_name: Optional[str] = None,
    bio: Optional[str] = None,
    weights: Optional[Dict[str, Any]] = None,
    risk_pref: Optional[str] = None,
    recovery_answer: Optional[str] = None,
) -> Dict[str, Any]:
    with _get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            raise ValueError("Kullanıcı bulunamadı.")

        new_name = (display_name.strip() if display_name is not None else row["display_name"]) or row["username"]
        new_bio = bio.strip() if bio is not None else (row["bio"] or "")
        new_weights = json.dumps(weights, ensure_ascii=False) if weights is not None else row["weights_json"]
        new_risk = risk_pref if risk_pref in ("ekonomik", "dengeli", "genis") else row["risk_pref"]
        new_rec_hash = row["recovery_hash"] if "recovery_hash" in row.keys() else ""
        if recovery_answer is not None and recovery_answer.strip():
            rec_norm = _normalize_recovery(recovery_answer)
            if len(rec_norm) < 2:
                raise ValueError("Kurtarma kelimesi en az 2 karakter olmalıdır.")
            new_rec_hash = _hash_password(rec_norm)

        conn.execute(
            "UPDATE users SET display_name = ?, bio = ?, weights_json = ?, risk_pref = ?, recovery_hash = ? WHERE id = ?",
            (new_name, new_bio, new_weights, new_risk, new_rec_hash, user_id),
        )
        updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return _format_user(updated)


def reset_password_with_recovery(username: str, email: str, recovery_answer: str, new_password: str) -> None:
    uname = (username or "").strip()
    em = (email or "").strip().lower()
    rec_norm = _normalize_recovery(recovery_answer)
    if not uname or not em or not rec_norm:
        raise ValueError("Kullanıcı adı, e-posta ve kurtarma kelimesi gereklidir.")
    if len(new_password or "") < 6:
        raise ValueError("Yeni şifre en az 6 karakter olmalıdır.")

    with _get_conn() as conn:
        row = conn.execute(
            "SELECT id, recovery_hash FROM users WHERE username = ? AND email = ?",
            (uname, em),
        ).fetchone()
        if not row:
            raise ValueError("Girilen kullanıcı adı ve e-posta ile eşleşen hesap bulunamadı.")
        stored_rec = row["recovery_hash"] or ""
        if not stored_rec:
            raise ValueError("Bu hesapta kurtarma kelimesi tanımlı değil. E-posta kodu veya yeni hesap kullanın.")
        if not _verify_password(rec_norm, stored_rec):
            raise ValueError("Kurtarma kelimesi hatalı.")

        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (_hash_password(new_password), row["id"]))
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (row["id"],))


def _send_reset_email(to_email: str, code: str) -> None:
    import smtplib
    from email.message import EmailMessage

    host = os.environ.get("SMTP_HOST", "")
    port = int(os.environ.get("SMTP_PORT", "587"))
    user = os.environ.get("SMTP_USER", "")
    pwd = os.environ.get("SMTP_PASS", "")
    sender = os.environ.get("SMTP_FROM", user)

    msg = EmailMessage()
    msg["Subject"] = "GanyanAI — Şifre Sıfırlama Kodunuz"
    msg["From"] = sender
    msg["To"] = to_email
    msg.set_content(
        f"Merhaba,\n\nGanyanAI şifre sıfırlama doğrulama kodunuz: {code}\n\n"
        "Bu kod 15 dakika boyunca geçerlidir. Eğer bu talebi siz oluşturmadıysanız bu e-postayı dikkate almayın."
    )

    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=15) as server:
            server.login(user, pwd)
            server.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=15) as server:
            server.starttls()
            server.login(user, pwd)
            server.send_message(msg)


def request_email_reset_code(identifier: str) -> None:
    if not smtp_configured():
        raise ValueError("E-posta gönderim servisi henüz yapılandırılmamış. Lütfen 'Kurtarma Kelimesi ile Sıfırla' seçeneğini kullanın.")
    ident = (identifier or "").strip()
    if not ident:
        raise ValueError("Kullanıcı adı veya e-posta girin.")

    with _get_conn() as conn:
        row = conn.execute(
            "SELECT id, email FROM users WHERE username = ? OR email = ?",
            (ident, ident.lower()),
        ).fetchone()
        if not row:
            # Avoid leaking whether an email exists; simply return silently
            return

        code = f"{secrets.randbelow(900000) + 100000}"
        now = datetime.datetime.now(datetime.timezone.utc)
        expires = (now + datetime.timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("UPDATE password_resets SET used = 1 WHERE user_id = ? AND used = 0", (row["id"],))
        conn.execute(
            "INSERT INTO password_resets (user_id, code_hash, expires_at, used, created_at) VALUES (?, ?, ?, 0, ?)",
            (row["id"], _hash_password(code), expires, now.strftime("%Y-%m-%d %H:%M:%S")),
        )
        _send_reset_email(row["email"], code)


def confirm_email_reset_code(identifier: str, code: str, new_password: str) -> None:
    ident = (identifier or "").strip()
    code_clean = (code or "").strip()
    if not ident or not code_clean:
        raise ValueError("E-posta/kullanıcı adı ve 6 haneli doğrulama kodu gereklidir.")
    if len(new_password or "") < 6:
        raise ValueError("Yeni şifre en az 6 karakter olmalıdır.")

    now = _now_iso()
    with _get_conn() as conn:
        user_row = conn.execute(
            "SELECT id FROM users WHERE username = ? OR email = ?",
            (ident, ident.lower()),
        ).fetchone()
        if not user_row:
            raise ValueError("Doğrulama kodu geçersiz veya süresi dolmuş.")

        reset_row = conn.execute(
            """
            SELECT id, code_hash FROM password_resets
            WHERE user_id = ? AND used = 0 AND expires_at > ?
            ORDER BY id DESC LIMIT 1
            """,
            (user_row["id"], now),
        ).fetchone()
        if not reset_row or not _verify_password(code_clean, reset_row["code_hash"]):
            raise ValueError("Doğrulama kodu hatalı veya süresi dolmuş.")

        conn.execute("UPDATE password_resets SET used = 1 WHERE id = ?", (reset_row["id"],))
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (_hash_password(new_password), user_row["id"]))
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_row["id"],))


def change_password(user_id: int, old_password: str, new_password: str) -> None:
    if len(new_password or "") < 6:
        raise ValueError("Yeni şifre en az 6 karakter olmalıdır.")
    with _get_conn() as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row or not _verify_password(old_password or "", row["password_hash"]):
            raise ValueError("Mevcut şifreniz hatalı.")
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (_hash_password(new_password), user_id),
        )


def save_coupon(user_id: int, data: Dict[str, Any]) -> Dict[str, Any]:
    city = (data.get("city") or "Hipodrom").strip()
    race_date = (data.get("race_date") or "").strip()
    title = (data.get("title") or "Altılı Ganyan").strip()
    risk_profile = (data.get("risk_profile") or "dengeli").strip()
    combinations = int(data.get("combinations") or 0)
    estimated_cost_tl = float(data.get("estimated_cost_tl") or 0.0)
    legs = data.get("legs") or []
    note = (data.get("note") or "").strip()
    now = _now_iso()

    with _get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO saved_coupons
            (user_id, city, race_date, title, risk_profile, combinations, estimated_cost_tl, legs_json, note, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                city,
                race_date,
                title,
                risk_profile,
                combinations,
                estimated_cost_tl,
                json.dumps(legs, ensure_ascii=False),
                note,
                now,
            ),
        )
        cid = int(cur.lastrowid)
        return {
            "id": cid,
            "city": city,
            "race_date": race_date,
            "title": title,
            "risk_profile": risk_profile,
            "combinations": combinations,
            "estimated_cost_tl": estimated_cost_tl,
            "legs": legs,
            "note": note,
            "created_at": now,
        }


def list_coupons(user_id: int) -> List[Dict[str, Any]]:
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM saved_coupons WHERE user_id = ? ORDER BY id DESC LIMIT 50",
            (user_id,),
        ).fetchall()
        out: List[Dict[str, Any]] = []
        for r in rows:
            try:
                legs = json.loads(r["legs_json"])
            except Exception:
                legs = []
            out.append({
                "id": r["id"],
                "city": r["city"],
                "race_date": r["race_date"],
                "title": r["title"],
                "risk_profile": r["risk_profile"],
                "combinations": r["combinations"],
                "estimated_cost_tl": r["estimated_cost_tl"],
                "legs": legs,
                "note": r["note"] or "",
                "created_at": r["created_at"],
            })
        return out


def delete_coupon(user_id: int, coupon_id: int) -> None:
    with _get_conn() as conn:
        conn.execute("DELETE FROM saved_coupons WHERE id = ? AND user_id = ?", (coupon_id, user_id))


def upsert_favorite_horse(
    user_id: int,
    horse_name: str,
    at_id: str = "",
    jockey: str = "",
    note: str = "",
) -> Dict[str, Any]:
    clean_name = (horse_name or "").strip()
    if not clean_name:
        raise ValueError("At ismi gerekli.")
    now = _now_iso()
    with _get_conn() as conn:
        conn.execute(
            """
            INSERT INTO favorite_horses (user_id, horse_name, at_id, jockey, note, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, horse_name) DO UPDATE SET
                at_id = CASE WHEN excluded.at_id != '' THEN excluded.at_id ELSE favorite_horses.at_id END,
                jockey = CASE WHEN excluded.jockey != '' THEN excluded.jockey ELSE favorite_horses.jockey END,
                note = excluded.note
            """,
            (user_id, clean_name, at_id or "", jockey or "", (note or "").strip(), now),
        )
        row = conn.execute(
            "SELECT * FROM favorite_horses WHERE user_id = ? AND horse_name = ?",
            (user_id, clean_name),
        ).fetchone()
        return {
            "id": row["id"],
            "horse_name": row["horse_name"],
            "at_id": row["at_id"] or "",
            "jockey": row["jockey"] or "",
            "note": row["note"] or "",
            "created_at": row["created_at"],
        }


def list_favorite_horses(user_id: int) -> List[Dict[str, Any]]:
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM favorite_horses WHERE user_id = ? ORDER BY id DESC",
            (user_id,),
        ).fetchall()
        return [
            {
                "id": r["id"],
                "horse_name": r["horse_name"],
                "at_id": r["at_id"] or "",
                "jockey": r["jockey"] or "",
                "note": r["note"] or "",
                "created_at": r["created_at"],
            }
            for r in rows
        ]


def delete_favorite_horse(user_id: int, fav_id: int) -> None:
    with _get_conn() as conn:
        conn.execute("DELETE FROM favorite_horses WHERE id = ? AND user_id = ?", (fav_id, user_id))


def delete_user(user_id: int, password: str) -> None:
    """Permanently deletes user account and all associated data (Apple App Store Guideline 5.1.1v)."""
    with _get_conn() as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row or not _verify_password(password or "", row["password_hash"]):
            raise ValueError("Hesap silme işlemi için girdiğiniz şifre hatalı.")
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM saved_coupons WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM favorite_horses WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))


init_db()
