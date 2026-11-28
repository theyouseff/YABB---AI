import pytest

from app.body import assess, unsafe_choice
from app.schemas import ProfileIn


@pytest.mark.parametrize("w,h,cat,goal", [
    (45, 175, "severe_under", "gain"),
    (55, 175, "under", "gain"),
    (70, 175, "normal", "maintain"),
    (85, 175, "over", "lose"),
    (100, 175, "obese1", "lose"),
    (115, 175, "obese2", "lose"),
    (160, 170, "obese3", "lose"),
])
def test_categories(w, h, cat, goal):
    a = assess(w, h, 30)
    assert a.category == cat and a.suggested_goal == goal


def test_example_160_170():
    a = assess(160, 170, 30)
    assert a.bmi == 55.4 and a.label == "III daraja semizlik" and a.see_doctor
    assert (a.healthy_min, a.healthy_max) == (53, 72)
    assert a.suggested_target == 144  # birinchi bosqich: −10%


def test_overweight_target_is_healthy_max():
    assert assess(85, 175, 30).suggested_target == 76


def test_teen_not_classified_with_adult_scale():
    assert assess(90, 160, 15).category == "teen"


def test_unsafe_choices_blocked():
    assert unsafe_choice("lose", 50, 175, 45)  # allaqachon kam vaznli
    assert "Sog'lom minimum" in unsafe_choice("lose", 75, 175, 50)
    assert unsafe_choice("lose", 85, 175, 76) is None
    with pytest.raises(ValueError, match="juda kam"):
        ProfileIn(first_name="A", sex="male", age=30, height_cm=175, weight_kg=75, goal="lose",
                  target_weight_kg=50, activity="low")
