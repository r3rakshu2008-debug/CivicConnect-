from machine_learning.urgency_model import UrgencyModel
from machine_learning.category_model import CategoryModel


def test_urgency_model_returns_supported_labels():
    model = UrgencyModel()
    result = model.predict("A major fire is blocking the public road")
    assert result["urgency"] in {"High", "Moderate", "Low"}
    assert 0 <= result["confidence"] <= 1
    assert "model_version" in result


def test_category_model_returns_supported_category():
    model = CategoryModel()
    result = model.predict("Large pothole damaging cars on the road")
    assert result["category"] in model.CATEGORIES
