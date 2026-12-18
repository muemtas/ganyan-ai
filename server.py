import json
import os
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Optional

import auth_db
import predictor
import sample_data
import tjk_fetcher

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")

MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
}


class RacingHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        pass

    def _send_cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self._send_cors()
        self.end_headers()

    def _send_json(self, data: Any, status: int = HTTPStatus.OK) -> None:
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._send_cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def _read_json_body(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8", errors="ignore")
        return json.loads(raw)

    def _get_token(self) -> Optional[str]:
        auth_header = self.headers.get("Authorization", "")
        if auth_header.lower().startswith("bearer "):
            return auth_header[7:].strip()
        return None

    def _require_user(self) -> Optional[Dict[str, Any]]:
        user = auth_db.get_user_by_token(self._get_token())
        if not user:
            self._send_json(
                {"ok": False, "auth_required": True, "error": "Devam etmek için lütfen giriş yapın."},
                status=HTTPStatus.UNAUTHORIZED,
            )
            return None
        return user

    def _serve_static(self, rel_path: str) -> None:
        if rel_path in ("", "/"):
            rel_path = "index.html"
        rel_path = rel_path.lstrip("/")
        safe_path = os.path.normpath(os.path.join(STATIC_DIR, rel_path))
        if not safe_path.startswith(STATIC_DIR) or not os.path.isfile(safe_path):
            self.send_error(HTTPStatus.NOT_FOUND, "Dosya bulunamadı")
            return
        ext = os.path.splitext(safe_path)[1].lower()
        ctype = MIME_TYPES.get(ext, "application/octet-stream")
        with open(safe_path, "rb") as f:
            content = f.read()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/api/auth/reset-methods":
            self._send_json({
                "ok": True,
                "email_enabled": auth_db.smtp_configured(),
                "recovery_enabled": True,
            })
            return

        if path == "/api/auth/me":
            user = auth_db.get_user_by_token(self._get_token())
            if not user:
                self._send_json({"ok": False, "auth_required": True})
                return
            self._send_json({
                "ok": True,
                "user": user,
                "coupons": auth_db.list_coupons(user["id"]),
                "favorites": auth_db.list_favorite_horses(user["id"]),
            })
            return

        if path.startswith("/api/"):
            user = self._require_user()
            if not user:
                return

            if path == "/api/profile/coupons":
                self._send_json({"ok": True, "coupons": auth_db.list_coupons(user["id"])})
                return

            if path == "/api/profile/favorites":
                self._send_json({"ok": True, "favorites": auth_db.list_favorite_horses(user["id"])})
                return

            if path == "/api/cities":
                date_str = qs.get("date", [None])[0]
                try:
                    cities = tjk_fetcher.fetch_cities(date_str)
                    self._send_json({"ok": True, "cities": cities, "date": tjk_fetcher.normalize_date_str(date_str)})
                except Exception as exc:
                    self._send_json({"ok": False, "error": f"TJK şehir listesi alınamadı: {exc}", "cities": []}, status=200)
                return

            if path == "/api/program":
                sehir_id = qs.get("sehir_id", [""])[0]
                sehir_adi = qs.get("sehir_adi", ["İstanbul"])[0]
                date_str = qs.get("date", [None])[0]
                risk = qs.get("risk", [user.get("risk_pref", "dengeli")])[0]
                if not sehir_id:
                    self._send_json({"ok": False, "error": "sehir_id parametresi gerekli."}, status=400)
                    return
                try:
                    raw_prog = tjk_fetcher.fetch_city_program(sehir_id, sehir_adi, date_str)
                    if not raw_prog.get("races"):
                        self._send_json({
                            "ok": False,
                            "error": f"{sehir_adi} için {raw_prog.get('date')} tarihinde koşu bulunamadı.",
                        })
                        return
                    predicted = predictor.predict_program(raw_prog, weights=user.get("weights"), risk_profile=risk)
                    self._send_json({"ok": True, "program": predicted})
                except Exception as exc:
                    self._send_json({"ok": False, "error": f"TJK programı çekilemedi: {exc}"})
                return

            if path == "/api/horse/history":
                at_id = qs.get("at_id", [""])[0]
                if not at_id:
                    self._send_json({"ok": False, "error": "at_id gerekli."}, status=400)
                    return
                try:
                    hist = tjk_fetcher.fetch_horse_history(at_id)
                    self._send_json({"ok": True, "at_id": at_id, "past_races": hist[:10]})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc), "past_races": []})
                return

            if path == "/api/sample":
                risk = qs.get("risk", [user.get("risk_pref", "dengeli")])[0]
                raw_prog = sample_data.get_sample_program()
                predicted = predictor.predict_program(raw_prog, weights=user.get("weights"), risk_profile=risk)
                self._send_json({"ok": True, "program": predicted})
                return

            self._send_json({"ok": False, "error": "Bilinmeyen uç nokta."}, status=404)
            return

        self._serve_static(path)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        try:
            body = self._read_json_body()
        except Exception as exc:
            self._send_json({"ok": False, "error": f"Geçersiz JSON: {exc}"}, status=400)
            return

        if path == "/api/auth/register":
            try:
                res = auth_db.register_user(
                    username=body.get("username", ""),
                    email=body.get("email", ""),
                    password=body.get("password", ""),
                    display_name=body.get("display_name", ""),
                    recovery_answer=body.get("recovery_answer", ""),
                )
                self._send_json({
                    "ok": True,
                    "token": res["token"],
                    "user": res["user"],
                    "coupons": [],
                    "favorites": [],
                })
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)
            return

        if path == "/api/auth/login":
            try:
                res = auth_db.login_user(
                    identifier=body.get("identifier", ""),
                    password=body.get("password", ""),
                )
                uid = res["user"]["id"]
                self._send_json({
                    "ok": True,
                    "token": res["token"],
                    "user": res["user"],
                    "coupons": auth_db.list_coupons(uid),
                    "favorites": auth_db.list_favorite_horses(uid),
                })
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)
            return

        if path == "/api/auth/forgot/recovery":
            try:
                auth_db.reset_password_with_recovery(
                    username=body.get("username", ""),
                    email=body.get("email", ""),
                    recovery_answer=body.get("recovery_answer", ""),
                    new_password=body.get("new_password", ""),
                )
                self._send_json({"ok": True, "message": "Şifreniz başarıyla sıfırlandı. Yeni şifrenizle giriş yapabilirsiniz."})
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)
            return

        if path == "/api/auth/forgot/email-request":
            try:
                auth_db.request_email_reset_code(identifier=body.get("identifier", ""))
                self._send_json({"ok": True, "message": "Kayıtlı e-posta adresinize 6 haneli sıfırlama kodu gönderildi."})
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"ok": False, "error": f"E-posta gönderilemedi: {exc}"}, status=500)
            return

        if path == "/api/auth/forgot/email-confirm":
            try:
                auth_db.confirm_email_reset_code(
                    identifier=body.get("identifier", ""),
                    code=body.get("code", ""),
                    new_password=body.get("new_password", ""),
                )
                self._send_json({"ok": True, "message": "Şifreniz başarıyla sıfırlandı. Yeni şifrenizle giriş yapabilirsiniz."})
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)
            return

        if path == "/api/auth/logout":
            auth_db.logout_token(self._get_token())
            self._send_json({"ok": True})
            return

        # All other POST endpoints require authenticated user
        user = self._require_user()
        if not user:
            return

        if path == "/api/profile/update":
            try:
                updated = auth_db.update_profile(
                    user_id=user["id"],
                    display_name=body.get("display_name"),
                    bio=body.get("bio"),
                    weights=body.get("weights"),
                    risk_pref=body.get("risk_pref"),
                    recovery_answer=body.get("recovery_answer"),
                )
                self._send_json({"ok": True, "user": updated})
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)
            return

        if path == "/api/profile/password":
            try:
                auth_db.change_password(
                    user_id=user["id"],
                    old_password=body.get("old_password", ""),
                    new_password=body.get("new_password", ""),
                )
                self._send_json({"ok": True})
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)
            return

        if path == "/api/profile/delete-account":
            try:
                auth_db.delete_user(
                    user_id=user["id"],
                    password=body.get("password", ""),
                )
                self._send_json({"ok": True})
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)
            return

        if path == "/api/profile/coupons":
            saved = auth_db.save_coupon(user["id"], body)
            self._send_json({"ok": True, "coupon": saved, "coupons": auth_db.list_coupons(user["id"])})
            return

        if path == "/api/profile/coupons/delete":
            cid = int(body.get("id") or 0)
            auth_db.delete_coupon(user["id"], cid)
            self._send_json({"ok": True, "coupons": auth_db.list_coupons(user["id"])})
            return

        if path == "/api/profile/favorites":
            try:
                fav = auth_db.upsert_favorite_horse(
                    user_id=user["id"],
                    horse_name=body.get("horse_name", ""),
                    at_id=str(body.get("at_id") or ""),
                    jockey=body.get("jockey", ""),
                    note=body.get("note", ""),
                )
                self._send_json({"ok": True, "favorite": fav, "favorites": auth_db.list_favorite_horses(user["id"])})
            except ValueError as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=400)
            return

        if path == "/api/profile/favorites/delete":
            fid = int(body.get("id") or 0)
            auth_db.delete_favorite_horse(user["id"], fid)
            self._send_json({"ok": True, "favorites": auth_db.list_favorite_horses(user["id"])})
            return

        if path == "/api/predict":
            program = body.get("program")
            weights = body.get("weights")
            risk = body.get("risk", "dengeli")
            if not program:
                self._send_json({"ok": False, "error": "program verisi eksik."}, status=400)
                return
            predicted = predictor.predict_program(program, weights=weights, risk_profile=risk)
            self._send_json({"ok": True, "program": predicted})
            return

        if path == "/api/race/deep-analyze":
            program = body.get("program")
            race_idx = int(body.get("race_idx", 0))
            weights = body.get("weights")
            risk = body.get("risk", "dengeli")
            if not program or not program.get("races") or race_idx >= len(program["races"]):
                self._send_json({"ok": False, "error": "Geçersiz koşu verisi."}, status=400)
                return
            tjk_fetcher.enrich_race_history(program["races"][race_idx])
            predicted = predictor.predict_program(program, weights=weights, risk_profile=risk)
            self._send_json({"ok": True, "program": predicted})
            return

        if path == "/api/import/csv":
            csv_text = body.get("csv", "")
            city_name = body.get("city", "Özel Program")
            risk = body.get("risk", "dengeli")
            weights = body.get("weights")
            try:
                raw_prog = tjk_fetcher.parse_uploaded_csv(csv_text, city_name=city_name)
                if not raw_prog.get("races"):
                    self._send_json({"ok": False, "error": "CSV içinde geçerli koşu/at satırı bulunamadı."})
                    return
                predicted = predictor.predict_program(raw_prog, weights=weights, risk_profile=risk)
                self._send_json({"ok": True, "program": predicted})
            except Exception as exc:
                self._send_json({"ok": False, "error": f"CSV ayrıştırma hatası: {exc}"})
            return

        self._send_json({"ok": False, "error": "Bilinmeyen uç nokta."}, status=404)


def _get_lan_ip() -> str:
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def main() -> None:
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8765"))
    server = ThreadingHTTPServer((host, port), RacingHandler)
    lan_ip = _get_lan_ip()
    print("TJK At Yarışı Tahmin Sistemi çalışıyor:")
    print(f"  Bilgisayar : http://127.0.0.1:{port}")
    print(f"  Telefon/Ağ : http://{lan_ip}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nSunucu kapatılıyor...")
        server.server_close()


if __name__ == "__main__":
    main()
