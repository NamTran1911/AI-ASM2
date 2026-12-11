import csv
import os
import shutil
import tempfile
import threading
from datetime import datetime
from typing import Dict, List, Optional

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATETIME_FMT = "%Y-%m-%d %H:%M:%S"

ORDER_FIELDS = [
    "order_id",
    "customer_name",
    "product_description",
    "priority",
    "status",
    "created_at",
    "updated_at",
]

ORDER_LOG_FIELDS = [
    "log_id",
    "order_id",
    "action",
    "recipient",
    "email_subject",
    "email_content",
    "status",
    "created_at",
]

USER_FIELDS = [
    "user_id",
    "username",
    "email",
    "full_name",
    "role",
    "password_hash",
    "created_at",
]

PASSWORD_RESET_FIELDS = [
    "reset_id",
    "email",
    "otp_hash",
    "expires_at",
    "used",
    "created_at",
]

_csv_lock = threading.RLock()


def _is_dir_writable(directory: str) -> bool:
    try:
        os.makedirs(directory, exist_ok=True)
        fd, test_path = tempfile.mkstemp(prefix=".write_test_", dir=directory)
        os.close(fd)
        os.remove(test_path)
        return True
    except OSError:
        return False


def _is_serverless_readonly() -> bool:
    return bool(os.getenv("VERCEL") or os.getenv("VERCEL_ENV") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"))


def _resolve_csv_path(env_key: str, default_filename: str) -> str:
    env_val = os.getenv(env_key, "").strip()
    raw = env_val or default_filename
    primary_path = raw if os.path.isabs(raw) else os.path.join(BASE_DIR, raw)

    # Respect explicit absolute paths (e.g. test temp dirs) when their parent is writable
    if env_val and os.path.isabs(raw) and _is_dir_writable(os.path.dirname(primary_path)):
        return primary_path

    if not _is_serverless_readonly() and _is_dir_writable(os.path.dirname(primary_path)):
        return primary_path

    runtime_dir = os.path.join(tempfile.gettempdir(), "orderai_data")
    runtime_path = os.path.join(runtime_dir, os.path.basename(primary_path))
    with _csv_lock:
        if not os.path.exists(runtime_path) and os.path.exists(primary_path):
            os.makedirs(runtime_dir, exist_ok=True)
            shutil.copy2(primary_path, runtime_path)
    return runtime_path


def get_orders_csv_path() -> str:
    return _resolve_csv_path("ORDERS_CSV_PATH", "orders_test_1000.csv")


def get_order_logs_csv_path() -> str:
    return _resolve_csv_path("ORDER_LOGS_CSV_PATH", "order_logs.csv")


def get_users_csv_path() -> str:
    return _resolve_csv_path("USERS_CSV_PATH", "users.csv")


def get_password_resets_csv_path() -> str:
    return _resolve_csv_path("PASSWORD_RESETS_CSV_PATH", "password_resets.csv")


def _ensure_csv_file(path: str, fieldnames: List[str]) -> None:
    if os.path.exists(path):
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()


def _read_rows(path: str, fieldnames: List[str]) -> List[Dict[str, str]]:
    _ensure_csv_file(path, fieldnames)
    with open(path, "r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        return [
            dict(row)
            for row in reader
            if any(v is not None and str(v).strip() != "" for v in row.values())
        ]


def _write_rows(path: str, fieldnames: List[str], rows: List[Dict[str, object]]) -> None:
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".tmp_", suffix=".csv", dir=directory)
    try:
        with os.fdopen(fd, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        os.replace(tmp_path, path)
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise


def _parse_order(row: Dict[str, str]) -> Dict[str, object]:
    return {
        "order_id": int(row["order_id"]),
        "customer_name": row.get("customer_name", ""),
        "product_description": row.get("product_description", ""),
        "priority": row.get("priority", "Medium"),
        "status": row.get("status", "Pending"),
        "created_at": row.get("created_at") or datetime.now().strftime(DATETIME_FMT),
        "updated_at": row.get("updated_at") or row.get("created_at") or datetime.now().strftime(DATETIME_FMT),
    }


def _parse_order_log(row: Dict[str, str]) -> Dict[str, object]:
    return {
        "log_id": int(row["log_id"]),
        "order_id": int(row["order_id"]),
        "action": row.get("action", "AUTO_EMAIL_REPLY"),
        "recipient": row.get("recipient") or None,
        "email_subject": row.get("email_subject") or None,
        "email_content": row.get("email_content", ""),
        "status": row.get("status", "SENT"),
        "created_at": row.get("created_at") or datetime.now().strftime(DATETIME_FMT),
    }


def list_orders(
    priority: Optional[str] = None,
    status: Optional[str] = None,
    search: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    sort_by: str = "order_id",
    sort_dir: str = "desc",
) -> List[Dict[str, object]]:
    with _csv_lock:
        orders = [_parse_order(r) for r in _read_rows(get_orders_csv_path(), ORDER_FIELDS)]

    if priority:
        orders = [o for o in orders if o["priority"] == priority]
    if status:
        orders = [o for o in orders if o["status"] == status]
    if search and search.strip():
        kw = search.strip().lower()
        orders = [
            o
            for o in orders
            if kw in str(o["order_id"]).lower()
            or kw in str(o["customer_name"]).lower()
            or kw in str(o["product_description"]).lower()
        ]
    if date_from and date_from.strip():
        df = date_from.strip()[:10]
        orders = [o for o in orders if str(o["created_at"])[:10] >= df]
    if date_to and date_to.strip():
        dt = date_to.strip()[:10]
        orders = [o for o in orders if str(o["created_at"])[:10] <= dt]

    reverse = (sort_dir or "desc").lower() != "asc"
    priority_rank = {"High": 3, "Medium": 2, "Low": 1}

    if sort_by == "priority":
        orders.sort(key=lambda o: (priority_rank.get(str(o["priority"]), 0), int(o["order_id"])), reverse=reverse)
    elif sort_by in ("created_at", "updated_at", "customer_name", "status"):
        orders.sort(key=lambda o: str(o.get(sort_by, "")).lower(), reverse=reverse)
    else:
        orders.sort(key=lambda o: int(o["order_id"]), reverse=reverse)

    return orders


def get_order(order_id: int) -> Optional[Dict[str, object]]:
    with _csv_lock:
        for row in _read_rows(get_orders_csv_path(), ORDER_FIELDS):
            if int(row["order_id"]) == order_id:
                return _parse_order(row)
    return None


def create_order(
    customer_name: str,
    product_description: str,
    priority: str,
    status: str = "Pending",
) -> Dict[str, object]:
    now_str = datetime.now().strftime(DATETIME_FMT)
    with _csv_lock:
        path = get_orders_csv_path()
        rows = _read_rows(path, ORDER_FIELDS)
        next_id = max((int(r["order_id"]) for r in rows), default=0) + 1
        new_row = {
            "order_id": next_id,
            "customer_name": customer_name,
            "product_description": product_description,
            "priority": priority,
            "status": status,
            "created_at": now_str,
            "updated_at": now_str,
        }
        rows.append(new_row)
        _write_rows(path, ORDER_FIELDS, rows)
        return _parse_order({k: str(v) for k, v in new_row.items()})


def update_order(
    order_id: int,
    customer_name: Optional[str] = None,
    product_description: Optional[str] = None,
    priority: Optional[str] = None,
    status: Optional[str] = None,
) -> Optional[Dict[str, object]]:
    now_str = datetime.now().strftime(DATETIME_FMT)
    with _csv_lock:
        path = get_orders_csv_path()
        rows = _read_rows(path, ORDER_FIELDS)
        updated_row = None
        for row in rows:
            if int(row["order_id"]) == order_id:
                if customer_name is not None:
                    row["customer_name"] = customer_name
                if product_description is not None:
                    row["product_description"] = product_description
                if priority is not None:
                    row["priority"] = priority
                if status is not None:
                    row["status"] = status
                row["updated_at"] = now_str
                updated_row = dict(row)
                break

        if updated_row is None:
            return None

        _write_rows(path, ORDER_FIELDS, rows)
        return _parse_order(updated_row)


def delete_order(order_id: int) -> bool:
    with _csv_lock:
        orders_path = get_orders_csv_path()
        rows = _read_rows(orders_path, ORDER_FIELDS)
        remaining = [r for r in rows if int(r["order_id"]) != order_id]
        if len(remaining) == len(rows):
            return False
        _write_rows(orders_path, ORDER_FIELDS, remaining)

        logs_path = get_order_logs_csv_path()
        if os.path.exists(logs_path):
            log_rows = _read_rows(logs_path, ORDER_LOG_FIELDS)
            remaining_logs = [r for r in log_rows if int(r["order_id"]) != order_id]
            if len(remaining_logs) != len(log_rows):
                _write_rows(logs_path, ORDER_LOG_FIELDS, remaining_logs)
        return True


def create_order_log(
    order_id: int,
    email_content: str,
    action: str = "AUTO_EMAIL_REPLY",
    recipient: Optional[str] = None,
    email_subject: Optional[str] = None,
    status: str = "SENT",
) -> Dict[str, object]:
    now_str = datetime.now().strftime(DATETIME_FMT)
    with _csv_lock:
        path = get_order_logs_csv_path()
        rows = _read_rows(path, ORDER_LOG_FIELDS)
        next_id = max((int(r["log_id"]) for r in rows), default=0) + 1
        new_row = {
            "log_id": next_id,
            "order_id": order_id,
            "action": action,
            "recipient": recipient or "",
            "email_subject": email_subject or "",
            "email_content": email_content,
            "status": status,
            "created_at": now_str,
        }
        rows.append(new_row)
        _write_rows(path, ORDER_LOG_FIELDS, rows)
        return _parse_order_log({k: str(v) for k, v in new_row.items()})


def list_order_logs(order_id: int) -> List[Dict[str, object]]:
    with _csv_lock:
        logs = [
            _parse_order_log(r)
            for r in _read_rows(get_order_logs_csv_path(), ORDER_LOG_FIELDS)
            if int(r["order_id"]) == order_id
        ]
    logs.sort(key=lambda l: int(l["log_id"]), reverse=True)
    return logs


def list_all_logs(limit: int = 50) -> List[Dict[str, object]]:
    with _csv_lock:
        logs = [_parse_order_log(r) for r in _read_rows(get_order_logs_csv_path(), ORDER_LOG_FIELDS)]
    logs.sort(key=lambda l: int(l["log_id"]), reverse=True)
    return logs[:limit]


# --- User & Password Reset Management ---

def _parse_user(row: Dict[str, str]) -> Dict[str, object]:
    return {
        "user_id": int(row["user_id"]),
        "username": row.get("username", ""),
        "email": row.get("email", ""),
        "full_name": row.get("full_name", ""),
        "role": row.get("role", "staff"),
        "password_hash": row.get("password_hash", ""),
        "created_at": row.get("created_at") or datetime.now().strftime(DATETIME_FMT),
    }


def ensure_default_users() -> None:
    from app.auth import hash_password

    with _csv_lock:
        path = get_users_csv_path()
        rows = _read_rows(path, USER_FIELDS)
        existing_usernames = {str(r.get("username", "")).strip().lower() for r in rows}
        existing_emails = {str(r.get("email", "")).strip().lower() for r in rows}
        if "admin" in existing_usernames and "staff" in existing_usernames:
            return

        now_str = datetime.now().strftime(DATETIME_FMT)
        next_id = max(
            (int(r["user_id"]) for r in rows if str(r.get("user_id", "")).strip().isdigit()),
            default=0,
        ) + 1
        seed_defs = [
            ("admin", "admin@ordersai.vn", "Quản trị viên Hệ thống", "admin", "Admin@123"),
            ("staff", "staff@ordersai.vn", "Nhân viên Vận hành", "staff", "Staff@123"),
        ]
        changed = False
        for username, email, full_name, role, raw_pw in seed_defs:
            if username in existing_usernames or email in existing_emails:
                continue
            rows.append({
                "user_id": next_id,
                "username": username,
                "email": email,
                "full_name": full_name,
                "role": role,
                "password_hash": hash_password(raw_pw),
                "created_at": now_str,
            })
            next_id += 1
            changed = True

        if changed:
            _write_rows(path, USER_FIELDS, rows)


def get_user_by_identifier(identifier: str) -> Optional[Dict[str, object]]:
    ensure_default_users()
    ident = identifier.strip().lower()
    with _csv_lock:
        for row in _read_rows(get_users_csv_path(), USER_FIELDS):
            if row.get("username", "").strip().lower() == ident or row.get("email", "").strip().lower() == ident:
                return _parse_user(row)
    return None


def get_user_by_email(email: str) -> Optional[Dict[str, object]]:
    ensure_default_users()
    target = email.strip().lower()
    with _csv_lock:
        for row in _read_rows(get_users_csv_path(), USER_FIELDS):
            if row.get("email", "").strip().lower() == target:
                return _parse_user(row)
    return None


def create_user(
    username: str,
    email: str,
    full_name: str,
    password_hash: str,
    role: str = "staff",
) -> Dict[str, object]:
    ensure_default_users()
    now_str = datetime.now().strftime(DATETIME_FMT)
    with _csv_lock:
        path = get_users_csv_path()
        rows = _read_rows(path, USER_FIELDS)
        next_id = max((int(r["user_id"]) for r in rows), default=0) + 1
        new_row = {
            "user_id": next_id,
            "username": username.strip(),
            "email": email.strip().lower(),
            "full_name": full_name.strip(),
            "role": role,
            "password_hash": password_hash,
            "created_at": now_str,
        }
        rows.append(new_row)
        _write_rows(path, USER_FIELDS, rows)
        return _parse_user({k: str(v) for k, v in new_row.items()})


def update_user_password(email: str, new_password_hash: str) -> bool:
    ensure_default_users()
    target = email.strip().lower()
    with _csv_lock:
        path = get_users_csv_path()
        rows = _read_rows(path, USER_FIELDS)
        updated = False
        for row in rows:
            if row.get("email", "").strip().lower() == target:
                row["password_hash"] = new_password_hash
                updated = True
                break
        if updated:
            _write_rows(path, USER_FIELDS, rows)
        return updated


def create_password_reset(email: str, otp_hash: str, expires_at_ts: int) -> None:
    now_str = datetime.now().strftime(DATETIME_FMT)
    target = email.strip().lower()
    with _csv_lock:
        path = get_password_resets_csv_path()
        rows = _read_rows(path, PASSWORD_RESET_FIELDS)
        # Invalidate previous unused resets for the same email
        for r in rows:
            if r.get("email", "").strip().lower() == target and r.get("used") != "1":
                r["used"] = "1"
        next_id = max((int(r["reset_id"]) for r in rows), default=0) + 1
        rows.append({
            "reset_id": next_id,
            "email": target,
            "otp_hash": otp_hash,
            "expires_at": str(expires_at_ts),
            "used": "0",
            "created_at": now_str,
        })
        _write_rows(path, PASSWORD_RESET_FIELDS, rows)


def verify_and_consume_reset_otp(email: str, otp_hash: str, now_ts: int) -> bool:
    target = email.strip().lower()
    with _csv_lock:
        path = get_password_resets_csv_path()
        rows = _read_rows(path, PASSWORD_RESET_FIELDS)
        for row in reversed(rows):
            if row.get("email", "").strip().lower() != target:
                continue
            if row.get("used") == "1":
                continue
            if int(row.get("expires_at", "0")) < now_ts:
                continue
            if row.get("otp_hash") == otp_hash:
                row["used"] = "1"
                _write_rows(path, PASSWORD_RESET_FIELDS, rows)
                return True
    return False
