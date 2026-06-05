from src.agent_core.validators.plan_validator import PlanValidator
from src.agent_core.validators.plan_quality_validator import PlanQualityValidator
from src.models import PlanStep, PlanTree, TreeNode


def test_plan_quality_validator_rejects_lunch_outside_lunch_window():
    steps = [
        PlanStep(step_id="s_001", time="18:00-19:30", type="meal", title="late lunch", meal_slot="lunch"),
    ]

    errors = PlanQualityValidator().validate_timeline_steps(steps)

    assert "lunch outside lunch window: late lunch" in errors


def test_plan_quality_validator_rejects_non_continuous_timeline():
    steps = [
        PlanStep(step_id="s_001", time="14:00-15:00", type="activity", title="first", poi_id="a_001"),
        PlanStep(step_id="s_002", time="15:30-16:30", type="activity", title="second", poi_id="a_002"),
    ]

    errors = PlanQualityValidator().validate_timeline_steps(steps)

    assert "timeline is not continuous before: second" in errors


def test_plan_validator_rejects_duplicate_main_meal_slots():
    tree = PlanTree(plan_id="p_test", main_node_ids=["n_001", "n_002"])
    tree.nodes["n_001"] = TreeNode(
        node_id="n_001",
        plan_id="p_test",
        title="lunch one",
        step=PlanStep(step_id="s_001", time="12:00-13:00", type="meal", title="lunch", meal_slot="lunch"),
    )
    tree.nodes["n_002"] = TreeNode(
        node_id="n_002",
        plan_id="p_test",
        title="lunch two",
        step=PlanStep(step_id="s_002", time="13:00-14:00", type="meal", title="lunch again", meal_slot="lunch"),
    )

    assert "duplicate meal slot: lunch" in PlanValidator().validate_tree(tree)


def test_plan_validator_rejects_ready_main_step_without_resource_id():
    tree = PlanTree(plan_id="p_test", main_node_ids=["n_001"], status="ready")
    tree.nodes["n_001"] = TreeNode(
        node_id="n_001",
        plan_id="p_test",
        title="activity without id",
        step=PlanStep(step_id="s_001", time="14:00-15:00", type="activity", title="activity without id"),
        transport_from_parent=None,
    )

    errors = PlanValidator().validate_tree(tree)

    assert "ready main node missing executable resource id: n_001" in errors


def test_plan_validator_rejects_ready_main_step_without_route():
    tree = PlanTree(plan_id="p_test", main_node_ids=["n_001"], status="ready")
    tree.nodes["n_001"] = TreeNode(
        node_id="n_001",
        plan_id="p_test",
        title="activity with id",
        step=PlanStep(step_id="s_001", time="14:00-15:00", type="activity", title="activity with id", poi_id="a_001"),
        transport_from_parent=None,
    )

    errors = PlanValidator().validate_tree(tree)

    assert "ready main node missing route: n_001" in errors


def test_plan_quality_validator_rejects_lunch_and_dinner_reusing_same_restaurant():
    steps = [
        {"step": {"type": "meal", "title": "lunch", "restaurant_id": "r_001", "meal_slot": "lunch"}},
        {"step": {"type": "meal", "title": "dinner", "restaurant_id": "r_001", "meal_slot": "dinner"}},
    ]

    errors = PlanQualityValidator().validate_main_payloads(steps)

    assert "meal restaurant reused across main chain: r_001" in errors


def test_plan_quality_validator_rejects_non_main_meal_resource_as_meal():
    steps = [
        {
            "step": {
                "type": "meal",
                "title": "霸王茶姬晚餐",
                "restaurant_id": "r_drink",
                "meal_slot": "dinner",
                "is_main_meal": True,
            }
        }
    ]

    errors = PlanQualityValidator().validate_main_payloads(steps)

    assert "non-main-meal resource marked as meal: 霸王茶姬晚餐" in errors

