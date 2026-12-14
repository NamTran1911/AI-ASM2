import os
import re
import tempfile
from datetime import datetime
from typing import Dict, List, Optional

import joblib
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.model_selection import train_test_split

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VEC_PATH = os.path.join(BASE_DIR, "models", "vectorizer.pkl")
MODEL_PATH = os.path.join(BASE_DIR, "models", "model.pkl")
RUNTIME_MODEL_DIR = os.path.join(tempfile.gettempdir(), "orderai_data", "models")
TRAIN_DATASET_PATH = os.path.join(BASE_DIR, "ml_training", "orders_dataset.csv")

PRIORITY_LABELS = ["High", "Medium", "Low"]


def load_artifacts():
    runtime_vec = os.path.join(RUNTIME_MODEL_DIR, "vectorizer.pkl")
    runtime_clf = os.path.join(RUNTIME_MODEL_DIR, "model.pkl")
    vec_src = runtime_vec if os.path.exists(runtime_vec) else VEC_PATH
    clf_src = runtime_clf if os.path.exists(runtime_clf) else MODEL_PATH
    try:
        vec = joblib.load(vec_src)
        clf = joblib.load(clf_src)
        return vec, clf
    except Exception as e:
        print(f"Không thể load model .pkl (sẽ dùng dự đoán từ khóa cơ bản): {e}")
        return None, None


vectorizer, model = load_artifacts()


def clean_text(text: str) -> str:
    text = str(text).lower().strip()
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _extract_top_keywords_for_prediction(X_row, predicted_label: str, top_n: int = 5) -> List[Dict[str, object]]:
    if vectorizer is None or model is None or not hasattr(model, "coef_"):
        return []
    classes = list(model.classes_)
    if predicted_label not in classes:
        return []
    class_idx = classes.index(predicted_label)
    feature_names = vectorizer.get_feature_names_out()
    coefs = model.coef_[class_idx]

    nonzero_idx = X_row.nonzero()[1]
    contributions = []
    for idx in nonzero_idx:
        score = float(X_row[0, idx] * coefs[idx])
        if score > 0:
            contributions.append({"term": str(feature_names[idx]), "weight": round(score, 4)})
    contributions.sort(key=lambda item: item["weight"], reverse=True)
    return contributions[:top_n]


def _explicit_urgent_phrase(cleaned: str) -> Optional[str]:
    phrases = (
        "giao hàng gấp",
        "giao hang gap",
        "giao gấp",
        "giao gap",
        "cần gấp",
        "can gap",
        "hỏa tốc",
        "hoa toc",
        "khẩn cấp",
        "khan cap",
        "giao ngay",
        "giao trong hôm nay",
        "giao trong hom nay",
        "giao trong ngày",
        "giao trong ngay",
        "urgent",
    )
    if re.search(
        r"\b(?:không|chưa|khong|chua)\s+(?:(?:cần|can)\s+)?"
        r"(?:(?:giao|deliver)\s+)?(?:gấp|gap|hỏa tốc|hoa toc|khẩn cấp|khan cap|ngay)\b",
        cleaned,
    ):
        return None
    return next((phrase for phrase in phrases if phrase in cleaned), None)


def predict_priority(description: str) -> Dict[str, object]:
    cleaned = clean_text(description)

    urgent_phrase = _explicit_urgent_phrase(cleaned)
    if urgent_phrase:
        return {
            "priority": "High",
            "confidence": 0.8,
            "probabilities": {"High": 0.8, "Medium": 0.15, "Low": 0.05},
            "top_keywords": [{"term": urgent_phrase, "weight": 0.8}],
            "description_cleaned": cleaned,
        }

    if model is not None and vectorizer is not None:
        X = vectorizer.transform([cleaned])
        pred = str(model.predict(X)[0])
        probabilities = {"High": 0.0, "Medium": 0.0, "Low": 0.0}
        confidence = 0.85

        if hasattr(model, "predict_proba"):
            proba_arr = model.predict_proba(X)[0]
            for label, prob in zip(model.classes_, proba_arr):
                probabilities[str(label)] = round(float(prob), 4)
            confidence = float(max(proba_arr))
        else:
            probabilities[pred] = 1.0

        return {
            "priority": pred,
            "confidence": round(confidence, 4),
            "probabilities": probabilities,
            "top_keywords": _extract_top_keywords_for_prediction(X, pred),
            "description_cleaned": cleaned,
        }

    # Fallback when .pkl model is unavailable
    if any(kw in cleaned for kw in ["hỏa tốc", "hoa toc", "gấp", "gap", "khẩn cấp", "khan cap", "vip"]):
        return {
            "priority": "High",
            "confidence": 0.8,
            "probabilities": {"High": 0.8, "Medium": 0.15, "Low": 0.05},
            "top_keywords": [],
            "description_cleaned": cleaned,
        }
    if any(kw in cleaned for kw in ["phụ kiện", "phu kien", "giá rẻ", "gia re", "sample", "pre order"]):
        return {
            "priority": "Low",
            "confidence": 0.75,
            "probabilities": {"High": 0.05, "Medium": 0.2, "Low": 0.75},
            "top_keywords": [],
            "description_cleaned": cleaned,
        }
    return {
        "priority": "Medium",
        "confidence": 0.7,
        "probabilities": {"High": 0.1, "Medium": 0.7, "Low": 0.2},
        "top_keywords": [],
        "description_cleaned": cleaned,
    }


def predict_batch(descriptions: List[str]) -> Dict[str, object]:
    results = []
    counts = {"High": 0, "Medium": 0, "Low": 0}
    for idx, desc in enumerate(descriptions):
        text = str(desc).strip()
        if not text:
            continue
        res = predict_priority(text)
        counts[res["priority"]] = counts.get(res["priority"], 0) + 1
        results.append({
            "index": idx + 1,
            "product_description": text,
            **res,
        })
    return {
        "total": len(results),
        "summary": counts,
        "items": results,
    }


def get_top_features_per_class(top_n: int = 8) -> Dict[str, List[Dict[str, object]]]:
    if vectorizer is None or model is None or not hasattr(model, "coef_"):
        return {lbl: [] for lbl in PRIORITY_LABELS}
    feature_names = vectorizer.get_feature_names_out()
    result = {}
    for class_idx, label in enumerate(model.classes_):
        coefs = model.coef_[class_idx]
        top_indices = np.argsort(coefs)[-top_n:][::-1]
        result[str(label)] = [
            {"term": str(feature_names[i]), "weight": round(float(coefs[i]), 3)}
            for i in top_indices
        ]
    return result


def evaluate_model(dataset_source: str = "test_split", live_orders: Optional[List[Dict[str, object]]] = None) -> Dict[str, object]:
    if model is None or vectorizer is None:
        return {"error": "Model chưa được nạp."}

    if dataset_source == "live_orders" and live_orders:
        texts = [clean_text(str(o["product_description"])) for o in live_orders]
        y_true = [str(o["priority"]) for o in live_orders]
        source_label = f"Dữ liệu đơn hàng thực tế ({len(live_orders)} đơn)"
    else:
        if not os.path.exists(TRAIN_DATASET_PATH):
            return {"error": "Không tìm thấy file ml_training/orders_dataset.csv"}
        df = pd.read_csv(TRAIN_DATASET_PATH)
        df["clean_text"] = df["product_description"].apply(clean_text)
        if dataset_source == "full_train_dataset":
            texts = df["clean_text"].tolist()
            y_true = df["priority"].tolist()
            source_label = f"Toàn bộ tập huấn luyện ({len(df)} mẫu)"
        else:
            _, X_test, _, y_test = train_test_split(
                df["clean_text"], df["priority"], test_size=0.2, random_state=42
            )
            texts = X_test.tolist()
            y_true = y_test.tolist()
            source_label = f"Tập kiểm thử 20% ({len(texts)} mẫu)"

    X_vec = vectorizer.transform(texts)
    y_pred = [str(p) for p in model.predict(X_vec)]

    acc = float(accuracy_score(y_true, y_pred))
    macro_f1 = float(f1_score(y_true, y_pred, labels=PRIORITY_LABELS, average="macro", zero_division=0))
    weighted_f1 = float(f1_score(y_true, y_pred, labels=PRIORITY_LABELS, average="weighted", zero_division=0))
    macro_precision = float(precision_score(y_true, y_pred, labels=PRIORITY_LABELS, average="macro", zero_division=0))
    macro_recall = float(recall_score(y_true, y_pred, labels=PRIORITY_LABELS, average="macro", zero_division=0))

    cm = confusion_matrix(y_true, y_pred, labels=PRIORITY_LABELS).tolist()
    report = classification_report(y_true, y_pred, labels=PRIORITY_LABELS, output_dict=True, zero_division=0)

    per_class = {}
    for lbl in PRIORITY_LABELS:
        cls_rep = report.get(lbl, {})
        per_class[lbl] = {
            "precision": round(float(cls_rep.get("precision", 0.0)), 4),
            "recall": round(float(cls_rep.get("recall", 0.0)), 4),
            "f1_score": round(float(cls_rep.get("f1-score", 0.0)), 4),
            "support": int(cls_rep.get("support", 0)),
        }

    return {
        "dataset_source": dataset_source,
        "source_label": source_label,
        "sample_count": len(y_true),
        "model_type": type(model).__name__,
        "vocab_size": int(len(vectorizer.vocabulary_)) if hasattr(vectorizer, "vocabulary_") else 0,
        "metrics": {
            "accuracy": round(acc, 4),
            "macro_f1": round(macro_f1, 4),
            "weighted_f1": round(weighted_f1, 4),
            "macro_precision": round(macro_precision, 4),
            "macro_recall": round(macro_recall, 4),
        },
        "labels": PRIORITY_LABELS,
        "confusion_matrix": cm,
        "per_class": per_class,
        "top_features": get_top_features_per_class(top_n=8),
    }


def retrain_model(include_live_orders: bool = False, live_orders: Optional[List[Dict[str, object]]] = None) -> Dict[str, object]:
    global vectorizer, model

    if not os.path.exists(TRAIN_DATASET_PATH):
        raise FileNotFoundError("Không tìm thấy ml_training/orders_dataset.csv")

    df = pd.read_csv(TRAIN_DATASET_PATH)[["product_description", "priority"]].copy()
    if include_live_orders and live_orders:
        live_df = pd.DataFrame([
            {"product_description": o["product_description"], "priority": o["priority"]}
            for o in live_orders
            if o.get("priority") in PRIORITY_LABELS and o.get("product_description")
        ])
        df = pd.concat([df, live_df], ignore_index=True)

    df["clean_text"] = df["product_description"].apply(clean_text)
    X_train, _, y_train, _ = train_test_split(
        df["clean_text"], df["priority"], test_size=0.2, random_state=42
    )

    new_vec = TfidfVectorizer(ngram_range=(1, 2))
    X_train_vec = new_vec.fit_transform(X_train)

    new_model = LogisticRegression(max_iter=1000, random_state=42)
    new_model.fit(X_train_vec, y_train)

    is_serverless = bool(os.getenv("VERCEL") or os.getenv("VERCEL_ENV") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"))
    target_dir = RUNTIME_MODEL_DIR if is_serverless else os.path.dirname(MODEL_PATH)
    try:
        os.makedirs(target_dir, exist_ok=True)
        joblib.dump(new_vec, os.path.join(target_dir, "vectorizer.pkl"))
        joblib.dump(new_model, os.path.join(target_dir, "model.pkl"))
    except OSError:
        os.makedirs(RUNTIME_MODEL_DIR, exist_ok=True)
        joblib.dump(new_vec, os.path.join(RUNTIME_MODEL_DIR, "vectorizer.pkl"))
        joblib.dump(new_model, os.path.join(RUNTIME_MODEL_DIR, "model.pkl"))

    vectorizer = new_vec
    model = new_model

    eval_res = evaluate_model("test_split")
    eval_res["retrained"] = True
    eval_res["total_training_samples"] = len(df)
    return eval_res


def _build_operational_recommendations(description: str, priority: str, confidence: float) -> List[Dict[str, str]]:
    text = clean_text(description)
    recs: List[Dict[str, str]] = []

    if priority == "High":
        recs.append({
            "type": "urgent",
            "title": "Ưu tiên xử lý & giao hỏa tốc",
            "detail": "Đẩy đơn vào hàng đợi Express/2H, phân bổ shipper ngay và kích hoạt email xác nhận tự động.",
        })
    elif priority == "Medium":
        recs.append({
            "type": "standard",
            "title": "Xếp lịch giao tiêu chuẩn (24-48h)",
            "detail": "Gom đơn theo tuyến giao hàng trong ngày hoặc ngày kế tiếp để tối ưu chi phí vận chuyển.",
        })
    else:
        recs.append({
            "type": "economy",
            "title": "Đóng gói tiết kiệm / ghép đơn",
            "detail": "Phù hợp tuyến giao tiết kiệm 3-5 ngày hoặc chờ đủ hàng pre-order trước khi xuất kho.",
        })

    if any(k in text for k in ["y tế", "y te", "thuốc", "thuoc", "bệnh", "benh", "insulin", "oxy"]):
        recs.append({
            "type": "medical",
            "title": "Kiểm tra điều kiện bảo quản y tế",
            "detail": "Đảm bảo niêm phong, giữ lạnh (nếu cần) và gọi xác nhận trực tiếp với người nhận trước khi xuất kho.",
        })
    if any(k in text for k in ["cẩn thận", "can than", "dễ vỡ", "de vo", "gốm", "gom", "sứ", "su"]):
        recs.append({
            "type": "packaging",
            "title": "Đóng gói chống sốc 2 lớp",
            "detail": "Dán tem 'Hàng dễ vỡ', chèn xốp nổ và kiểm tra kỹ ngoại quan trước khi bàn giao đơn vị vận chuyển.",
        })
    if any(k in text for k in ["giờ hành chính", "gio hanh chinh", "công ty", "cong ty", "nghỉ trưa", "nghi trua"]):
        recs.append({
            "type": "schedule",
            "title": "Ghi chú khung giờ giao cho shipper",
            "detail": "Giao trong giờ hành chính (tránh 12h-13h hoặc cuối tuần theo ghi chú khách hàng).",
        })
    if any(k in text for k in ["kiểm hàng", "kiem hang", "đồng kiểm", "dong kiem"]):
        recs.append({
            "type": "cod",
            "title": "Bật chế độ cho đồng kiểm",
            "detail": "Ghi chú cho phép khách kiểm tra ngoại quan/số lượng sản phẩm trước khi thanh toán.",
        })
    if any(k in text for k in ["pre order", "đặt trước", "dat truoc", "chờ đủ hàng", "cho du hang"]):
        recs.append({
            "type": "preorder",
            "title": "Theo dõi tồn kho hàng đặt trước",
            "detail": "Đặt trạng thái Pending, gửi thông báo dự kiến ngày nhập kho cho khách hàng.",
        })

    if confidence < 0.65:
        recs.append({
            "type": "review",
            "title": "Đề xuất nhân viên duyệt lại",
            "detail": f"Độ tin cậy AI đạt {round(confidence * 100)}%, nên kiểm tra nhanh mô tả để xác nhận đúng độ ưu tiên.",
        })

    return recs


def recommend_for_order(
    description: str,
    orders: List[Dict[str, object]],
    customer_name: str = "Quý khách",
    top_k: int = 5,
    exclude_order_id: Optional[int] = None,
) -> Dict[str, object]:
    prediction = predict_priority(description)
    actions = _build_operational_recommendations(description, prediction["priority"], prediction["confidence"])

    similar_orders = []
    avg_resolution_hours = None
    similar_completion_rate = None

    if orders and vectorizer is not None:
        candidates = [o for o in orders if exclude_order_id is None or int(o["order_id"]) != exclude_order_id]
        if candidates:
            cand_texts = [clean_text(str(o["product_description"])) for o in candidates]
            query_vec = vectorizer.transform([prediction["description_cleaned"]])
            cand_vecs = vectorizer.transform(cand_texts)
            sims = cosine_similarity(query_vec, cand_vecs)[0]
            top_indices = np.argsort(sims)[-top_k:][::-1]

            completed_hours = []
            completed_count = 0
            for idx in top_indices:
                sim_score = float(sims[idx])
                if sim_score <= 0.01:
                    continue
                o = candidates[int(idx)]
                if o.get("status") == "Completed":
                    completed_count += 1
                    try:
                        c_dt = datetime.strptime(str(o["created_at"])[:19], "%Y-%m-%d %H:%M:%S")
                        u_dt = datetime.strptime(str(o["updated_at"])[:19], "%Y-%m-%d %H:%M:%S")
                        diff_h = max(0.0, (u_dt - c_dt).total_seconds() / 3600.0)
                        completed_hours.append(diff_h)
                    except Exception:
                        pass
                similar_orders.append({
                    "order_id": int(o["order_id"]),
                    "customer_name": str(o["customer_name"]),
                    "product_description": str(o["product_description"]),
                    "priority": str(o["priority"]),
                    "status": str(o["status"]),
                    "similarity": round(sim_score, 4),
                    "created_at": str(o["created_at"]),
                })

            if similar_orders:
                similar_completion_rate = round(completed_count / len(similar_orders), 4)
            if completed_hours:
                avg_resolution_hours = round(sum(completed_hours) / len(completed_hours), 1)

    sla_map = {
        "High": "Giao nhanh 2h - 4h (Ưu tiên cao)",
        "Medium": "Giao tiêu chuẩn 24h - 48h",
        "Low": "Giao tiết kiệm 3 - 5 ngày",
    }

    suggested_email = (
        f"Chào {customer_name or 'Quý khách'},\n\n"
        f"Hệ thống đã tiếp nhận đơn hàng với nội dung: \"{description.strip()}\".\n"
        f"Đơn hàng của bạn được phân loại mức ưu tiên {prediction['priority']} ({sla_map.get(prediction['priority'], '')}).\n"
        f"Chúng tôi sẽ cập nhật mã vận đơn và thời gian giao dự kiến đến bạn sớm nhất.\n\n"
        f"Trân trọng,\nĐội ngũ Hỗ trợ Khách hàng"
    )

    return {
        "prediction": prediction,
        "recommended_sla": sla_map.get(prediction["priority"], "Tiêu chuẩn"),
        "actions": actions,
        "similar_orders": similar_orders,
        "historical_insights": {
            "similar_count": len(similar_orders),
            "similar_completion_rate": similar_completion_rate,
            "avg_resolution_hours": avg_resolution_hours,
        },
        "suggested_email": suggested_email,
    }
