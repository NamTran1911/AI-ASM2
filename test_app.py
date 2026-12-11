import os
import tempfile
from fastapi.testclient import TestClient

# Use isolated temp CSVs for users/resets during test so we don't pollute workspace
_tmp_dir = tempfile.mkdtemp(prefix="orderai_test_")
os.environ["USERS_CSV_PATH"] = os.path.join(_tmp_dir, "users.csv")
os.environ["PASSWORD_RESETS_CSV_PATH"] = os.path.join(_tmp_dir, "password_resets.csv")

from app.main import app  # noqa: E402
from app.database import list_order_logs  # noqa: E402

client = TestClient(app)


def run_tests():
    # 1. Health check (public)
    res = client.get("/api/health")
    assert res.status_code == 200
    print("[OK] Health check:", res.json())

    # 2. Auth guard: unauthenticated request should return 401
    assert client.get("/api/orders").status_code == 401
    print("[OK] Auth guard chặn truy cập chưa đăng nhập (401)")

    # 3. Login with seeded admin account
    res_login = client.post("/api/auth/login", json={
        "identifier": "admin",
        "password": "Admin@123",
    })
    assert res_login.status_code == 200
    token = res_login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/auth/me", headers=headers).status_code == 200
    print("[OK] Đăng nhập admin & xác thực JWT thành công")

    # 4. Register + Forgot Password + Reset Password flow
    res_reg = client.post("/api/auth/register", json={
        "username": "testuser",
        "email": "testuser@ordersai.vn",
        "full_name": "Test User",
        "password": "Password123",
    })
    assert res_reg.status_code == 201
    res_forgot = client.post("/api/auth/forgot-password", json={"email": "testuser@ordersai.vn"})
    assert res_forgot.status_code == 200
    otp = res_forgot.json()["demo_otp"]
    res_reset = client.post("/api/auth/reset-password", json={
        "email": "testuser@ordersai.vn",
        "otp": otp,
        "new_password": "NewPassword456",
    })
    assert res_reset.status_code == 200
    res_relogin = client.post("/api/auth/login", json={
        "identifier": "testuser@ordersai.vn",
        "password": "NewPassword456",
    })
    assert res_relogin.status_code == 200
    print("[OK] Đăng ký + Quên mật khẩu (OTP) + Đặt lại mật khẩu hoạt động thực tế")

    # 5. ML Prediction (Single & Batch), Evaluation, Retrain & Recommendation
    res_pred = client.post("/api/orders/predict", headers=headers, json={
        "product_description": "Giao hỏa tốc 2h laptop Dell XPS 15 khách cần gấp"
    })
    assert res_pred.status_code == 200
    pred_data = res_pred.json()
    assert pred_data["priority"] == "High"
    assert "probabilities" in pred_data and "top_keywords" in pred_data
    print("[OK] Dự đoán AI đơn lẻ:", pred_data["priority"], pred_data["confidence"])

    res_batch = client.post("/api/orders/predict-batch", headers=headers, json={
        "descriptions": [
            "Đơn y tế khẩn cấp insulin giao ngay",
            "Phụ kiện cáp sạc pre-order chờ đủ hàng",
        ]
    })
    assert res_batch.status_code == 200
    assert res_batch.json()["total"] == 2
    print("[OK] Dự đoán hàng loạt (Batch):", res_batch.json()["summary"])

    res_eval = client.get("/api/ml/evaluate?source=test_split", headers=headers)
    assert res_eval.status_code == 200
    eval_data = res_eval.json()
    assert eval_data["metrics"]["accuracy"] > 0.7
    assert len(eval_data["confusion_matrix"]) == 3
    print("[OK] Đánh giá mô hình:", eval_data["metrics"])

    res_retrain = client.post("/api/ml/retrain", headers=headers)
    assert res_retrain.status_code == 200
    assert res_retrain.json()["retrained"] is True
    print("[OK] Huấn luyện lại mô hình (Retrain) thành công:", res_retrain.json()["metrics"])

    res_rec = client.post("/api/orders/recommend", headers=headers, json={
        "product_description": "Bộ chén dĩa gốm sứ Minh Long dễ vỡ, giao giờ hành chính, cho kiểm hàng",
        "customer_name": "Chị Lan",
        "top_k": 3,
    })
    assert res_rec.status_code == 200
    rec_data = res_rec.json()
    assert len(rec_data["actions"]) >= 1
    assert len(rec_data["similar_orders"]) >= 1
    print("[OK] Hệ thống gợi ý AI:", len(rec_data["actions"]), "hành động,", len(rec_data["similar_orders"]), "đơn tương tự")

    # 6. Analytics & Charts API
    res_ana = client.get("/api/analytics/summary?group_by=week", headers=headers)
    assert res_ana.status_code == 200
    ana = res_ana.json()
    assert ana["kpis"]["total_orders"] >= 1000
    assert len(ana["timeline"]) > 0
    print("[OK] Thống kê & Biểu đồ:", ana["kpis"])

    # 7. Orders Paginated, Filter, Export & CRUD
    res_page = client.get("/api/orders/paginated?page=1&page_size=15&priority=High", headers=headers)
    assert res_page.status_code == 200
    assert len(res_page.json()["items"]) == 15

    res_export = client.get("/api/orders/export?priority=High", headers=headers)
    assert res_export.status_code == 200
    assert "text/csv" in res_export.headers["content-type"]

    res_list = client.get("/api/orders", headers=headers)
    initial_count = len(res_list.json())

    res_create = client.post("/api/orders", headers=headers, json={
        "customer_name": "Nguyễn Văn Test",
        "product_description": "Giao gấp thiết bị y tế trong ngày",
        "priority": "High",
        "status": "Pending"
    })
    assert res_create.status_code == 201
    order_id = res_create.json()["order_id"]

    logs = list_order_logs(order_id)
    assert len(logs) > 0, "Chưa có log email được tạo!"

    assert client.put(f"/api/orders/{order_id}", headers=headers, json={"status": "Completed"}).status_code == 200
    assert client.get(f"/api/orders/{order_id}", headers=headers).json()["status"] == "Completed"
    assert client.delete(f"/api/orders/{order_id}", headers=headers).status_code == 200
    assert len(client.get("/api/orders", headers=headers).json()) == initial_count
    print("[OK] Phân trang, Lọc, Xuất CSV & CRUD đơn hàng hoạt động hoàn chỉnh!")


if __name__ == "__main__":
    run_tests()
