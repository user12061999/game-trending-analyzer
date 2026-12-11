"""User-maintained release information; verification is explicit and scoped to a source."""

from datetime import date, datetime
from urllib.parse import urlparse

from app.database.db import get_db_connection, get_upcoming_game_by_id


def save_entry(payload, entry_id=None):
    values = dict(payload)
    values["title"] = values["title"].strip()
    if not values["title"]:
        raise ValueError("Cần tên game.")
    for field in ("source_url", "store_url", "icon_url", "banner_url"):
        value = values.get(field, "").strip()
        parsed = urlparse(value)
        if value and (parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password):
            raise ValueError("Liên kết phải là HTTP(S) và không chứa thông tin đăng nhập.")
        values[field] = value
    verified = values["verification_status"] == "verified"
    if verified and not values["source_url"]:
        raise ValueError("Cần URL thông báo chính thức hoặc store khi xác minh thông tin.")
    checked = values.get("last_verified_at")
    if checked and checked > date.today():
        raise ValueError("Ngày xác minh không được ở tương lai.")
    values["last_verified_at"] = (checked or date.today()).isoformat() if verified else None
    release = values.get("expected_release_date")
    values["expected_release_date"] = release.isoformat() if release else ""
    values.update(data_source="manual", is_user_edited=1, updated_at=datetime.now().isoformat(timespec="seconds"))
    conn = get_db_connection()
    try:
        if entry_id is not None:
            original = conn.execute("SELECT * FROM upcoming_mobile_games WHERE id=?", (entry_id,)).fetchone()
            if not original:
                raise LookupError("Không tìm thấy game trong Radar.")
            values["original_title"] = original["original_title"] or original["title"]
            values["original_platform"] = original["original_platform"] or original["platform"]
        duplicate = conn.execute("SELECT id FROM upcoming_mobile_games WHERE lower(trim(title))=lower(?) AND platform=? AND id!=?",
                                 (values["title"], values["platform"], entry_id or -1)).fetchone()
        if duplicate:
            raise ValueError("Game và nền tảng này đã có trong Radar; hãy sửa mục hiện có.")
        if entry_id is None:
            columns = list(values)
            cur = conn.execute(f"INSERT INTO upcoming_mobile_games ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})", tuple(values.values()))
            entry_id = cur.lastrowid
        else:
            cur = conn.execute("UPDATE upcoming_mobile_games SET " + ",".join(f"{k}=?" for k in values) + " WHERE id=?",
                               (*values.values(), entry_id))
            if not cur.rowcount:
                raise LookupError("Không tìm thấy game trong Radar.")
        conn.commit()
    finally:
        conn.close()
    return get_upcoming_game_by_id(entry_id)
