import re
from collections import Counter, defaultdict
from datetime import datetime
from typing import Dict, List

STOPWORDS = {
    "và", "va", "của", "cua", "cho", "với", "voi", "khi", "trong", "ngoài", "ngoai",
    "đến", "den", "từ", "tu", "này", "nay", "đó", "do", "các", "cac", "một", "mot",
    "những", "nhung", "được", "duoc", "có", "co", "là", "la", "không", "khong", "ko",
    "trước", "trc", "truoc", "sau", "nhé", "nhe", "giúp", "giup", "mình", "minh",
    "shop", "khách", "khach", "đặt", "dat", "mua", "đơn", "don", "hàng", "hang",
    "giao", "tại", "tai", "ở", "o", "về", "ve", "rồi", "roi", "chút", "chut",
    "sl", "note", "check", "kỹ", "ky", "dùng", "dung", "theo", "như", "nhu",
}

TRACKED_PHRASES = [
    ("Hỏa tốc / Giao gấp", ["hỏa tốc", "hoa toc", "gấp", "gap", "khẩn cấp", "khan cap", "ngay trong"]),
    ("Y tế / Thuốc", ["y tế", "y te", "insulin", "oxy", "máy xông", "may xong"]),
    ("Gia dụng / Điện tử", ["nồi cơm", "noi com", "máy sấy", "may say", "tai nghe", "chuột", "chuot", "lọc ko khí", "loc khong khi"]),
    ("Kiểm hàng / Thanh toán", ["kiểm hàng", "kiem hang", "thanh toán", "thanh toan", "đã ck", "da ck"]),
    ("Giờ hành chính / Công ty", ["giờ hành chính", "gio hanh chinh", "công ty", "cong ty", "nghỉ trưa", "nghi trua"]),
    ("Đóng gói cẩn thận / Dễ vỡ", ["cẩn thận", "can than", "đóng gói", "dong goi", "gốm", "gom", "dễ vỡ"]),
    ("Pre-order / Đặt trước", ["pre-order", "pre order", "đặt trước", "dat truoc", "chờ đủ hàng"]),
    ("Tiết kiệm / Mẫu thử", ["tiết kiệm", "tiet kiem", "mẫu thử", "mau thu", "quà tặng", "qua tang", "bưu điện"]),
]


def compute_analytics(orders: List[Dict[str, object]], logs: List[Dict[str, object]], group_by: str = "week") -> Dict[str, object]:
    total = len(orders)
    priority_counts = {"High": 0, "Medium": 0, "Low": 0}
    status_counts = {"Pending": 0, "Processing": 0, "Completed": 0, "Cancelled": 0}
    status_by_priority = {
        st: {"High": 0, "Medium": 0, "Low": 0}
        for st in ("Pending", "Processing", "Completed", "Cancelled")
    }

    timeline_map = defaultdict(lambda: {"High": 0, "Medium": 0, "Low": 0, "total": 0})
    resolution_hours = []
    phrase_counts = Counter()

    for o in orders:
        prio = str(o.get("priority", "Medium"))
        st = str(o.get("status", "Pending"))
        if prio in priority_counts:
            priority_counts[prio] += 1
        if st in status_counts:
            status_counts[st] += 1
        if st in status_by_priority and prio in status_by_priority[st]:
            status_by_priority[st][prio] += 1

        created_str = str(o.get("created_at", ""))[:19]
        try:
            dt = datetime.strptime(created_str, "%Y-%m-%d %H:%M:%S")
            if group_by == "day":
                bucket = dt.strftime("%Y-%m-%d")
            elif group_by == "month":
                bucket = dt.strftime("%Y-%m")
            else:
                iso_year, iso_week, _ = dt.isocalendar()
                bucket = f"{iso_year}-W{iso_week:02d}"
            timeline_map[bucket][prio] = timeline_map[bucket].get(prio, 0) + 1
            timeline_map[bucket]["total"] += 1

            if st == "Completed":
                updated_str = str(o.get("updated_at", ""))[:19]
                u_dt = datetime.strptime(updated_str, "%Y-%m-%d %H:%M:%S")
                diff_h = max(0.0, (u_dt - dt).total_seconds() / 3600.0)
                resolution_hours.append(diff_h)
        except Exception:
            pass

        desc_lower = str(o.get("product_description", "")).lower()
        for label, patterns in TRACKED_PHRASES:
            if any(p in desc_lower for p in patterns):
                phrase_counts[label] += 1

    sorted_buckets = sorted(timeline_map.keys())
    timeline = [
        {"period": b, **timeline_map[b]}
        for b in sorted_buckets
    ]

    top_categories = [
        {"label": label, "count": count}
        for label, count in phrase_counts.most_common(8)
    ]

    # Top unigram keywords fallback/extra
    word_counter = Counter()
    for o in orders:
        tokens = re.findall(r"[a-zA-ZÀ-ỹ0-9]{3,}", str(o.get("product_description", "")).lower())
        for tok in tokens:
            if tok not in STOPWORDS and not tok.isdigit():
                word_counter[tok] += 1

    top_words = [{"word": w, "count": c} for w, c in word_counter.most_common(12)]

    completed = status_counts["Completed"]
    high = priority_counts["High"]
    avg_res = round(sum(resolution_hours) / len(resolution_hours), 1) if resolution_hours else 0.0

    return {
        "kpis": {
            "total_orders": total,
            "high_count": high,
            "medium_count": priority_counts["Medium"],
            "low_count": priority_counts["Low"],
            "high_rate": round((high / total * 100), 1) if total else 0.0,
            "completed_count": completed,
            "completion_rate": round((completed / total * 100), 1) if total else 0.0,
            "active_count": status_counts["Pending"] + status_counts["Processing"],
            "cancelled_count": status_counts["Cancelled"],
            "total_emails_sent": len(logs),
            "avg_resolution_hours": avg_res,
        },
        "priority_distribution": priority_counts,
        "status_distribution": status_counts,
        "status_by_priority": status_by_priority,
        "timeline": timeline,
        "top_categories": top_categories,
        "top_words": top_words,
    }
