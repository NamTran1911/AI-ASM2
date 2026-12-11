import os
import logging
from app.database import create_order_log
from app.gemini import get_gemini_client, get_gemini_model

logger = logging.getLogger(__name__)


def create_email_content(order_id: int, customer_name: str, product_description: str) -> str:
    prompt = (
        f"Hãy viết một email ngắn gọn, lịch sự bằng tiếng Việt gửi khách hàng {customer_name}.\n"
        f"Thông báo đơn hàng #{order_id} ({product_description}) đã được xếp loại ưu tiên cao (High Priority) "
        f"và đang được xử lý giao nhanh nhất có thể."
    )

    client = get_gemini_client()
    if client:
        try:
            response = client.models.generate_content(
                model=get_gemini_model(),
                contents=prompt,
            )
            if response.text and response.text.strip():
                return response.text.strip()
            raise RuntimeError("Gemini trả về nội dung email rỗng")
        except Exception as exc:
            logger.exception("Gemini không thể tạo email cho đơn hàng #%s", order_id)
            raise RuntimeError("Không thể tạo email bằng Gemini") from exc

    # Keep local demo behavior when Gemini is not configured.
    return (
        f"Chào {customer_name},\n\n"
        f"Cảm ơn bạn đã đặt hàng! Đơn hàng #{order_id} ({product_description}) của bạn "
        f"đã được ghi nhận ở mức Ưu tiên cao (High Priority).\n"
        f"Bộ phận kho và vận chuyển đang ưu tiên đóng gói để giao đến bạn sớm nhất.\n\n"
        f"Trân trọng,\nĐội ngũ Hỗ trợ Khách hàng"
    )


def send_email_background(order_id: int, customer_name: str, product_description: str):
    logger.info(f"Bắt đầu soạn email tự động cho đơn hàng #{order_id}")
    try:
        content = create_email_content(order_id, customer_name, product_description)
        create_order_log(
            order_id=order_id,
            action="AUTO_EMAIL_REPLY",
            recipient=customer_name,
            email_subject=f"Xác nhận ưu tiên xử lý đơn hàng #{order_id}",
            email_content=content,
            status="SENT",
        )
        logger.info(f"Đã lưu log email cho đơn hàng #{order_id}")
    except Exception:
        logger.exception("Lỗi xử lý email cho đơn hàng #%s", order_id)
