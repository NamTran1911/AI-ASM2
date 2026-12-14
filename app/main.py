import csv
import io
import logging
import math
import os
import secrets
import time
from typing import List, Optional

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import analytics, auth, database, ml
from app.gemini import get_gemini_api_key
from app.schemas import (
    BatchPredictRequest,
    ForgotPasswordRequest,
    LoginRequest,
    OrderCreate,
    OrderLogOut,
    OrderOut,
    OrderUpdate,
    PredictRequest,
    RecommendRequest,
    RegisterRequest,
    ResetPasswordRequest,
    UserOut,
)
from app.services import send_email_background

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

app = FastAPI(title="Hệ thống Quản lý Đơn hàng AI - Giai đoạn 2")

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))


@app.on_event("startup")
def on_startup():
    try:
        database.ensure_default_users()
    except Exception as exc:
        logging.warning("Không thể khởi tạo users mặc định khi startup: %s", exc)


@app.get("/favicon.ico", include_in_schema=False)
@app.get("/logo.ico", include_in_schema=False)
async def favicon():
    for candidate in (
        os.path.join(BASE_DIR, "static", "logo.ico"),
        os.path.join(BASE_DIR, "logo.ico"),
    ):
        if os.path.exists(candidate):
            return FileResponse(candidate, media_type="image/x-icon")
    raise HTTPException(status_code=404, detail="Logo not found")


@app.get("/")
async def home(request: Request):
    return templates.TemplateResponse(request, "index.html")


@app.get("/api/health")
async def health_check():
    gemini_enabled = bool(get_gemini_api_key())
    return {
        "status": "ok",
        "database": database.get_storage_backend(),
        "ml_model": "ready" if ml.model is not None else "fallback",
        "llm": "gemini" if gemini_enabled else "template",
        "prediction_provider": "gemini" if gemini_enabled else "local_ml",
    }


# ==================== AUTHENTICATION ====================

@app.post("/api/auth/login")
async def login(data: LoginRequest, response: Response):
    user = database.get_user_by_identifier(data.identifier)
    if not user or not auth.verify_password(data.password, str(user["password_hash"])):
        raise HTTPException(status_code=401, detail="Tên đăng nhập/email hoặc mật khẩu không đúng")

    token = auth.create_access_token(user)
    response.set_cookie(
        key="access_token",
        value=token,
        httponly=True,
        samesite="lax",
        max_age=auth.TOKEN_EXPIRE_SECONDS,
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "user_id": user["user_id"],
            "username": user["username"],
            "email": user["email"],
            "full_name": user["full_name"],
            "role": user["role"],
        },
    }


@app.post("/api/auth/register", status_code=201)
async def register(data: RegisterRequest, response: Response):
    username = data.username.strip()
    email = data.email.strip().lower()
    full_name = data.full_name.strip()

    if len(username) < 3:
        raise HTTPException(status_code=400, detail="Tên đăng nhập phải có ít nhất 3 ký tự")
    if len(full_name) < 2:
        raise HTTPException(status_code=400, detail="Họ và tên phải có ít nhất 2 ký tự")
    if "@" not in email or len(email) < 5:
        raise HTTPException(status_code=400, detail="Email không hợp lệ")

    if database.get_user_by_identifier(username):
        raise HTTPException(status_code=400, detail="Tên đăng nhập đã tồn tại")
    if database.get_user_by_email(email):
        raise HTTPException(status_code=400, detail="Email đã được sử dụng")

    user = database.create_user(
        username=username,
        email=email,
        full_name=full_name,
        password_hash=auth.hash_password(data.password),
        role="staff",
    )
    token = auth.create_access_token(user)
    response.set_cookie(
        key="access_token",
        value=token,
        httponly=True,
        samesite="lax",
        max_age=auth.TOKEN_EXPIRE_SECONDS,
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "user_id": user["user_id"],
            "username": user["username"],
            "email": user["email"],
            "full_name": user["full_name"],
            "role": user["role"],
        },
    }


@app.post("/api/auth/forgot-password")
async def forgot_password(data: ForgotPasswordRequest):
    user = database.get_user_by_email(data.email)
    if not user:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản với email này")

    otp = f"{secrets.randbelow(900000) + 100000}"
    expires_at = int(time.time()) + auth.RESET_OTP_EXPIRE_SECONDS
    database.create_password_reset(str(user["email"]), auth.hash_otp(otp), expires_at)

    sent_via_smtp = auth.send_reset_otp_email(str(user["email"]), str(user["full_name"]), otp)
    resp = {
        "message": (
            f"Đã gửi mã OTP đặt lại mật khẩu tới {user['email']}."
            if sent_via_smtp
            else "Đã tạo mã OTP đặt lại mật khẩu (chế độ demo không cần SMTP)."
        ),
        "delivery": "smtp" if sent_via_smtp else "demo_preview",
        "expires_in_minutes": 15,
    }
    if not sent_via_smtp:
        resp["demo_otp"] = otp
    return resp


@app.post("/api/auth/reset-password")
async def reset_password(data: ResetPasswordRequest):
    user = database.get_user_by_email(data.email)
    if not user:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản với email này")

    ok = database.verify_and_consume_reset_otp(
        email=str(user["email"]),
        otp_hash=auth.hash_otp(data.otp.strip()),
        now_ts=int(time.time()),
    )
    if not ok:
        raise HTTPException(status_code=400, detail="Mã OTP không đúng hoặc đã hết hạn")

    database.update_user_password(str(user["email"]), auth.hash_password(data.new_password))
    return {"message": "Đặt lại mật khẩu thành công. Bạn có thể đăng nhập bằng mật khẩu mới."}


@app.get("/api/auth/me", response_model=UserOut)
async def get_me(current_user: dict = Depends(auth.get_current_user)):
    return {
        "user_id": int(current_user["sub"]),
        "username": str(current_user["username"]),
        "email": str(current_user["email"]),
        "full_name": str(current_user["full_name"]),
        "role": str(current_user["role"]),
    }


@app.post("/api/auth/logout")
async def logout(response: Response):
    response.delete_cookie("access_token")
    return {"message": "Đã đăng xuất"}


# ==================== ORDERS & FILTERING ====================

def _require_order_storage() -> None:
    if not database.has_persistent_order_storage():
        raise HTTPException(
            status_code=503,
            detail="Cần cấu hình DATABASE_URL để tạo, sửa hoặc xóa đơn hàng trên môi trường serverless.",
        )


@app.get("/api/orders", response_model=List[OrderOut], dependencies=[Depends(auth.get_current_user)])
async def get_orders(
    priority: Optional[str] = None,
    status: Optional[str] = None,
    search: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    sort_by: str = "order_id",
    sort_dir: str = "desc",
):
    return database.list_orders(
        priority=priority,
        status=status,
        search=search,
        date_from=date_from,
        date_to=date_to,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )


@app.get("/api/orders/paginated", dependencies=[Depends(auth.get_current_user)])
async def get_orders_paginated(
    priority: Optional[str] = None,
    status: Optional[str] = None,
    search: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    sort_by: str = "order_id",
    sort_dir: str = "desc",
    page: int = Query(1, ge=1),
    page_size: int = Query(15, ge=5, le=100),
):
    all_orders = database.list_orders(
        priority=priority,
        status=status,
        search=search,
        date_from=date_from,
        date_to=date_to,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    total = len(all_orders)
    total_pages = max(1, math.ceil(total / page_size))
    safe_page = min(page, total_pages)
    start = (safe_page - 1) * page_size
    items = all_orders[start : start + page_size]
    return {
        "items": items,
        "total": total,
        "page": safe_page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


@app.get("/api/orders/export", dependencies=[Depends(auth.get_current_user)])
async def export_orders_csv(
    priority: Optional[str] = None,
    status: Optional[str] = None,
    search: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
):
    orders = database.list_orders(
        priority=priority,
        status=status,
        search=search,
        date_from=date_from,
        date_to=date_to,
    )
    output = io.StringIO()
    output.write("\ufeff")  # UTF-8 BOM for Excel
    writer = csv.DictWriter(output, fieldnames=database.ORDER_FIELDS)
    writer.writeheader()
    writer.writerows(orders)
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=orders_export.csv"},
    )


@app.get("/api/orders/{order_id}", response_model=OrderOut, dependencies=[Depends(auth.get_current_user)])
async def get_order_detail(order_id: int):
    order = database.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Không tìm thấy đơn hàng")
    return order


@app.post("/api/orders", response_model=OrderOut, status_code=201, dependencies=[Depends(auth.get_current_user)])
async def create_order(order_in: OrderCreate, background_tasks: BackgroundTasks):
    _require_order_storage()
    priority = order_in.priority
    if priority not in ("High", "Medium", "Low"):
        priority = ml.predict_priority(order_in.product_description)["priority"]

    new_order = database.create_order(
        customer_name=order_in.customer_name.strip(),
        product_description=order_in.product_description.strip(),
        priority=priority,
        status=order_in.status or "Pending",
    )

    if new_order["priority"] == "High":
        background_tasks.add_task(
            send_email_background,
            new_order["order_id"],
            new_order["customer_name"],
            new_order["product_description"],
        )

    return new_order


@app.put("/api/orders/{order_id}", response_model=OrderOut, dependencies=[Depends(auth.get_current_user)])
async def update_order(order_id: int, order_in: OrderUpdate, background_tasks: BackgroundTasks):
    _require_order_storage()
    existing = database.get_order(order_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Không tìm thấy đơn hàng")

    old_priority = existing["priority"]
    order = database.update_order(
        order_id=order_id,
        customer_name=order_in.customer_name.strip() if order_in.customer_name is not None else None,
        product_description=order_in.product_description.strip() if order_in.product_description is not None else None,
        priority=order_in.priority,
        status=order_in.status,
    )

    if order["priority"] == "High" and old_priority != "High":
        background_tasks.add_task(
            send_email_background,
            order["order_id"],
            order["customer_name"],
            order["product_description"],
        )

    return order


@app.delete("/api/orders/{order_id}", dependencies=[Depends(auth.get_current_user)])
async def delete_order(order_id: int):
    _require_order_storage()
    if not database.delete_order(order_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy đơn hàng")
    return {"message": "Đã xóa đơn hàng"}


@app.post("/api/orders/{order_id}/trigger-email", dependencies=[Depends(auth.get_current_user)])
async def trigger_email(order_id: int, background_tasks: BackgroundTasks):
    _require_order_storage()
    order = database.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Không tìm thấy đơn hàng")

    background_tasks.add_task(
        send_email_background,
        order["order_id"],
        order["customer_name"],
        order["product_description"],
    )
    return {"message": f"Đã gửi yêu cầu soạn email cho đơn #{order_id}"}


@app.get("/api/orders/{order_id}/logs", response_model=List[OrderLogOut], dependencies=[Depends(auth.get_current_user)])
async def get_order_logs(order_id: int):
    return database.list_order_logs(order_id)


@app.get("/api/logs", response_model=List[OrderLogOut], dependencies=[Depends(auth.get_current_user)])
async def get_all_logs(limit: int = Query(100, ge=1, le=500)):
    return database.list_all_logs(limit=limit)


# ==================== AI PREDICTION, EVALUATION & RECOMMENDATION ====================

@app.post("/api/orders/predict", dependencies=[Depends(auth.get_current_user)])
async def predict_order_api(data: PredictRequest):
    return ml.predict_priority(data.product_description)


@app.post("/api/orders/predict-batch", dependencies=[Depends(auth.get_current_user)])
async def predict_batch_api(data: BatchPredictRequest):
    return await ml.predict_batch(data.descriptions)


@app.post("/api/orders/recommend", dependencies=[Depends(auth.get_current_user)])
async def recommend_order_api(data: RecommendRequest):
    orders = database.list_orders()
    return await ml.recommend_for_order(
        description=data.product_description,
        orders=orders,
        customer_name=data.customer_name or "Quý khách",
        top_k=data.top_k,
    )


@app.get("/api/orders/{order_id}/recommend", dependencies=[Depends(auth.get_current_user)])
async def recommend_existing_order(order_id: int, top_k: int = Query(5, ge=1, le=15)):
    order = database.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Không tìm thấy đơn hàng")
    orders = database.list_orders()
    return await ml.recommend_for_order(
        description=str(order["product_description"]),
        orders=orders,
        customer_name=str(order["customer_name"]),
        top_k=top_k,
        exclude_order_id=order_id,
    )


@app.get("/api/ml/evaluate", dependencies=[Depends(auth.get_current_user)])
async def evaluate_ml_model(source: str = Query("test_split", pattern="^(test_split|full_train_dataset|live_orders)$")):
    live_orders = database.list_orders() if source == "live_orders" else None
    return ml.evaluate_model(dataset_source=source, live_orders=live_orders)


@app.post("/api/ml/retrain", dependencies=[Depends(auth.get_current_user)])
async def retrain_ml_model(include_live: bool = False):
    live_orders = database.list_orders() if include_live else None
    return ml.retrain_model(include_live_orders=include_live, live_orders=live_orders)


# ==================== ANALYTICS & CHARTS ====================

@app.get("/api/analytics/summary", dependencies=[Depends(auth.get_current_user)])
async def get_analytics_summary(
    priority: Optional[str] = None,
    status: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    group_by: str = Query("week", pattern="^(day|week|month)$"),
):
    orders = database.list_orders(
        priority=priority,
        status=status,
        date_from=date_from,
        date_to=date_to,
    )
    logs = database.list_all_logs(limit=10000)
    return analytics.compute_analytics(orders=orders, logs=logs, group_by=group_by)
