import unittest
from unittest.mock import patch

from app import ml


class _Vectorizer:
    def transform(self, texts):
        return texts


class _MediumModel:
    classes_ = ["High", "Medium", "Low"]

    def predict(self, features):
        return ["Medium"]

    def predict_proba(self, features):
        return [[0.1, 0.8, 0.1]]


class UrgentPriorityTests(unittest.TestCase):
    def predict_with_medium_model(self, description):
        with patch.object(ml, "model", _MediumModel()), patch.object(ml, "vectorizer", _Vectorizer()):
            return ml.predict_priority(description)

    def test_explicit_urgent_phrases_override_model_prediction(self):
        for description in ("Giao gấp", "Giao hàng gấp trong hôm nay", "Giao hỏa tốc"):
            with self.subTest(description=description):
                result = self.predict_with_medium_model(description)
                self.assertEqual(result["priority"], "High")

    def test_negated_urgency_does_not_override_model_prediction(self):
        result = self.predict_with_medium_model("Không cần giao gấp")
        self.assertEqual(result["priority"], "Medium")


if __name__ == "__main__":
    unittest.main()
