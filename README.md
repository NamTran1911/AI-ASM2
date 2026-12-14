# Hệ thống Quản lý & Phân loại Đơn hàng Tự động

Đồ án môn **Phát triển ứng dụng AI với Python** xây dựng bằng **FastAPI**, **CSV/PostgreSQL Storage**, **scikit-learn** và **Gemini API**.

## Chức năng chính

- **Quản lý đơn hàng (CRUD)**: Thêm, xem, tìm kiếm, lọc, sửa, xóa đơn hàng trên giao diện web.
- **Phân loại độ ưu tiên (ML)**: Tiền xử lý mô tả sản phẩm và vector hóa bằng `TfidfVectorizer`, phân loại `High / Medium / Low` bằng `LogisticRegression` (nạp từ `models/model.pkl`).
- **Tự động soạn email (LLM + BackgroundTasks)**: Đơn hàng `High` tự động kích hoạt `BackgroundTasks` gọi OpenAI (hoặc Gemini / mẫu dự phòng) soạn email và lưu vào `order_logs.csv`.
- **Bảo mật API**: Hỗ trợ xác thực qua header `X-API-Key` khi bật `REQUIRE_API_KEY=true`.

## Cấu trúc thư mục

- `app/main.py`: Khởi tạo FastAPI và toàn bộ API endpoints.
- `app/database.py`: Đọc/ghi dữ liệu đơn hàng và log email bằng CSV khi chạy local hoặc PostgreSQL khi có `DATABASE_URL`.
- `app/schemas.py`: Schema kiểm tra dữ liệu đầu vào/ra bằng Pydantic.
- `app/ml.py`: Load `model.pkl` & `vectorizer.pkl` để dự đoán độ ưu tiên.
- `app/services.py`: Hàm gọi OpenAI/Gemini soạn email và lưu log ở background.
- `ml_training/`: Script tạo dữ liệu mẫu (`generate_dataset.py`) và huấn luyện model (`train.py`).
- `api/index.py` & `vercel.json`: Cấu hình deploy lên Vercel.

## Cách chạy trên máy (Local)

1. Cài đặt thư viện:

   ```bash
   pip install -r requirements.txt
   ```

2. Tạo file `.env` (copy từ `.env.example`):

   ```env
   ORDERS_CSV_PATH=orders_test_1000.csv
   ORDER_LOGS_CSV_PATH=order_logs.csv
   DATABASE_URL=
   OPENAI_API_KEY=
   ```

3. (Tuỳ chọn) Huấn luyện lại model ML:

   ```bash
   python ml_training/generate_dataset.py
   python ml_training/train.py
   ```

4. Chạy server:

   ```bash
   uvicorn app.main:app --reload --port 8000
   ```

   FastAPI phục vụ cả giao diện web lẫn API xác thực. Mở `http://127.0.0.1:8000` (hoặc `http://127.0.0.1:8000/docs` để xem Swagger API); không mở `templates/index.html` trực tiếp hoặc dùng Live Server vì các request `/api/...` cần được gửi tới cùng server FastAPI.

   Kiểm tra server trước khi đăng nhập tại `http://127.0.0.1:8000/api/health`. Nếu không mở được địa chỉ này, hãy xác nhận lệnh `uvicorn` vẫn đang chạy và dùng đúng cổng `8000`. Không cần deploy lên Vercel để chạy local.

### Lưu trữ bền vững khi deploy

Vercel dùng filesystem tạm cho dữ liệu runtime, vì vậy không dùng CSV để lưu các đơn cần giữ lại sau khi refresh hoặc khi function khởi động lại. Hãy tạo một PostgreSQL database và cấu hình biến môi trường `DATABASE_URL` trong Vercel, ví dụ:

```env
DATABASE_URL=postgresql://USER:PASSWORD@HOST:5432/DATABASE?sslmode=require
```

Khi có `DATABASE_URL`, ứng dụng tự tạo bảng `orders` và `order_logs` rồi nhập dữ liệu CSV ban đầu nếu các bảng còn trống. Nếu không cấu hình biến này trên môi trường serverless, ứng dụng dùng CSV trong thư mục tạm để phục vụ demo; endpoint health sẽ cảnh báo và dữ liệu có thể mất khi function khởi động lại hoặc request chạy trên instance khác.

Chạy test:

   ```bash
   python -m unittest test_database test_ml
   python test_app.py
   ```
