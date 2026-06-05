# 测试执行器：验证步骤确认后执行结果汇总的正确性
from src.executor import Executor
from src.models import ExecuteRequest
from src.tools import MockToolProvider
from tests.fakes import FakeLLMClient

# 确认执行器对多步骤返回正确的成功计数和步骤顺序
def test_executor_returns_summary_for_confirmed_steps():
    executor = Executor(MockToolProvider())
    plan_snapshot = {
        "plan_id": "p_demo_001",
        "parsed": {"party_size": 3},
        "recommended_index": 0,
        "candidates": FakeLLMClient().parse_json("", "")["candidates"],
    }
    result = executor.execute(
        ExecuteRequest(plan_id="p_demo_001", candidate_id="c_001", confirmed_steps=["s_101", "s_102", "s_105"]),
        plan_snapshot,
    )

    assert result.plan_id == "p_demo_001"
    assert result.summary.success_count == 3
    assert result.summary.failed_count == 0
    assert [item.step_id for item in result.results] == ["s_101", "s_102", "s_105"]
    assert [item.action for item in result.results] == ["book_ride", "book_activity_ticket", "book_ride"]
    assert result.unsupported_actions == []


def test_executor_runs_selected_plan_tree_timeline_without_legacy_candidates():
    executor = Executor(MockToolProvider())
    plan_snapshot = {
        "plan_id": "p_tree_001",
        "parsed": {"party_size": 2},
        "timeline": [
            {
                "step_id": "t_001",
                "type": "transport",
                "time": "14:00-14:20",
                "title": "前往颐和园",
                "transport_from_parent": {
                    "origin_name": "中关村",
                    "destination_name": "颐和园",
                    "recommended_mode": "taxi",
                    "options": [{"mode": "taxi", "duration_minutes": 20, "distance_km": 4.5, "is_recommended": True}],
                },
            },
            {
                "step_id": "s_001",
                "type": "activity",
                "time": "14:30-16:30",
                "title": "颐和园皇家园林",
                "poi_id": "a_001",
            },
        ],
    }

    result = executor.execute(
        ExecuteRequest(plan_id="p_tree_001", candidate_id="n_001", confirmed_steps=["t_001", "s_001"]),
        plan_snapshot,
    )

    assert result.status == "success"
    assert result.summary.success_count == 2
    assert result.summary.failed_count == 0
    assert [item.action for item in result.results] == ["book_ride", "book_activity_ticket"]
    assert result.unsupported_actions == []


def test_executor_canonicalizes_amap_local_poi_ids_from_timeline():
    executor = Executor(MockToolProvider())
    plan_snapshot = {
        "plan_id": "p_tree_amap_local",
        "parsed": {"party_size": 2},
        "timeline": [
            {
                "step_id": "s_bookstore",
                "type": "activity",
                "time": "14:30-15:30",
                "title": "唐宁书店（四海城店）",
                "poi_id": "amap_B0GRY5UQGF",
            },
        ],
    }

    result = executor.execute(
        ExecuteRequest(plan_id="p_tree_amap_local", confirmed_steps=["s_bookstore"]),
        plan_snapshot,
    )

    assert result.status == "success"
    assert result.summary.success_count == 1
    assert result.summary.failed_count == 0
    assert result.results[0].action == "book_activity_ticket"
    assert "a_amap_B0GRY5UQGF" in result.results[0].result["order_id"]


def test_executor_treats_cafe_activity_as_no_reservation_visit_even_with_saved_ticket_action():
    executor = Executor(MockToolProvider())
    plan_snapshot = {
        "plan_id": "p_cafe_visit",
        "parsed": {"party_size": 2},
        "candidates": [
            {
                "candidate_id": "c_cafe",
                "timeline": [
                    {
                        "step_id": "s_cafe",
                        "type": "activity",
                        "time": "14:00-15:00",
                        "title": "sidetrack cafe",
                        "poi_id": "a_missing_cafe",
                        "category": "咖啡厅",
                    }
                ],
                "actions": [
                    {"type": "book_activity_ticket", "target": "a_missing_cafe", "step_id": "s_cafe", "time": "14:00"}
                ],
            }
        ],
    }

    result = executor.execute(
        ExecuteRequest(plan_id="p_cafe_visit", candidate_id="c_cafe", confirmed_steps=["s_cafe"]),
        plan_snapshot,
    )

    assert result.status == "success"
    assert result.summary.success_count == 1
    assert result.summary.failed_count == 0
    assert result.results[0].action == "visit_activity"
    assert result.results[0].result["visit_type"] == "no_reservation_required"
    assert "无需系统预约" in result.results[0].result["detail"]
    assert "demo availability data" not in str(result.model_dump())


def test_executor_respects_selected_walk_transport_mode():
    executor = Executor(MockToolProvider())
    plan_snapshot = {
        "plan_id": "p_tree_walk",
        "parsed": {"party_size": 1},
        "timeline": [
            {
                "step_id": "t_001",
                "type": "transport",
                "time": "14:00-14:12",
                "title": "前往静享辣味川菜",
                "transport_from_parent": {
                    "origin_name": "中关村",
                    "destination_name": "静享辣味川菜",
                    "recommended_mode": "taxi",
                    "options": [
                        {"mode": "taxi", "duration_minutes": 6, "distance_km": 0.9, "is_recommended": True},
                        {"mode": "walk", "duration_minutes": 14, "distance_km": 0.9, "is_recommended": False},
                    ],
                },
            }
        ],
    }

    result = executor.execute(
        ExecuteRequest(
            plan_id="p_tree_walk",
            confirmed_steps=["t_001"],
            selected_transport_modes={"t_001": "walk"},
        ),
        plan_snapshot,
    )

    assert result.status == "success"
    assert result.results[0].action == "self_transport"
    assert "无需系统预订" in result.results[0].result["detail"]


def test_executor_book_ride_returns_vehicle_details_and_uses_idempotency_key():
    executor = Executor(MockToolProvider())
    plan_snapshot = {
        "plan_id": "p_tree_ride",
        "parsed": {"party_size": 3, "weather_context": {"risk_level": "low", "current": {"condition": "晴"}}},
        "timeline": [
            {
                "step_id": "t_001",
                "type": "transport",
                "time": "18:00-18:20",
                "title": "前往广州酒家",
                "transport_from_parent": {
                    "origin_name": "广东省博物馆",
                    "destination_name": "广州酒家·粤宴花城",
                    "recommended_mode": "taxi",
                    "options": [{"mode": "taxi", "duration_minutes": 20, "distance_km": 4.5, "is_recommended": True}],
                },
            }
        ],
    }

    first = executor.execute(ExecuteRequest(plan_id="p_tree_ride", confirmed_steps=["t_001"]), plan_snapshot)
    second = executor.execute(ExecuteRequest(plan_id="p_tree_ride", confirmed_steps=["t_001"]), plan_snapshot)

    assert first.status == "success"
    assert first.results[0].action == "book_ride"
    assert first.results[0].result["driver"] != "Demo Driver"
    assert first.results[0].result["vehicle"] != "Demo EV"
    assert first.results[0].result["license_plate"].startswith("粤A·")
    assert first.results[0].result["reservation_type"] == "scheduled"
    assert first.results[0].result["scheduled_pickup_time"] == "18:00"
    assert first.results[0].result["pickup_time"] == "18:00"
    assert "pickup_eta_minutes" not in first.results[0].result
    assert first.results[0].result["executed_at"]
    assert first.results[0].result["executed_time"]
    assert first.results[0].result["driver"] == second.results[0].result["driver"]
    assert first.results[0].result["license_plate"] == second.results[0].result["license_plate"]


def test_executor_book_ride_dispatch_failure_exposes_fallback_suggestion():
    executor = Executor(MockToolProvider())
    plan_snapshot = {
        "plan_id": "p_tree_ride_fail",
        "parsed": {"party_size": 2, "weather_context": {"risk_level": "high", "current": {"condition": "台风暴雨红色预警"}}},
        "timeline": [
            {
                "step_id": "t_001",
                "type": "transport",
                "time": "18:00-18:20",
                "title": "前往广州酒家",
                "transport_from_parent": {
                    "origin_name": "广东省博物馆",
                    "destination_name": "广州酒家·粤宴花城",
                    "recommended_mode": "taxi",
                    "options": [{"mode": "taxi", "duration_minutes": 20, "distance_km": 4.5, "is_recommended": True}],
                },
            }
        ],
    }

    result = executor.execute(ExecuteRequest(plan_id="p_tree_ride_fail", confirmed_steps=["t_001"]), plan_snapshot)

    assert result.status == "requires_decision"
    assert result.results == []
    assert result.summary.failed_count == 0
    assert result.summary.pending_count == 1
    assert result.decision_required[0].step_id == "t_001"
    assert result.decision_required[0].action == "book_ride"
    assert {option["id"] for option in result.decision_required[0].options} >= {"keep_retry", "switch_metro"}


def test_executor_common_thunderstorm_ride_still_books_vehicle():
    executor = Executor(MockToolProvider())
    plan_snapshot = {
        "plan_id": "p_tree_ride_thunderstorm",
        "parsed": {"party_size": 1, "weather_context": {"risk_level": "high", "current": {"condition": "雷阵雨", "wind_level": 1}}},
        "timeline": [
            {
                "step_id": "t_001",
                "type": "transport",
                "time": "14:00-14:13",
                "title": "前往余荫山房",
                "transport_from_parent": {
                    "origin_name": "万博",
                    "destination_name": "余荫山房",
                    "recommended_mode": "taxi",
                    "options": [{"mode": "taxi", "duration_minutes": 13, "distance_km": 2.2, "is_recommended": True}],
                },
            }
        ],
    }

    result = executor.execute(ExecuteRequest(plan_id="p_tree_ride_thunderstorm", confirmed_steps=["t_001"]), plan_snapshot)

    assert result.status == "success"
    assert result.results[0].action == "book_ride"
    assert result.results[0].result["reservation_type"] == "scheduled"
    assert result.decision_required == []


def test_executor_auto_aligns_activity_ticket_time_to_available_slot():
    executor = Executor(MockToolProvider())
    plan_snapshot = {
        "plan_id": "p_tree_ticket_align",
        "parsed": {"party_size": 1},
        "timeline": [
            {
                "step_id": "s_001",
                "type": "activity",
                "time": "14:13-15:43",
                "title": "余荫山房",
                "poi_id": "a_012",
            }
        ],
    }

    result = executor.execute(ExecuteRequest(plan_id="p_tree_ticket_align", confirmed_steps=["s_001"]), plan_snapshot)

    assert result.status == "success"
    assert result.results[0].result["requested_time"] == "14:13"
    assert result.results[0].result["resolved_time"] == "14:30"
    assert result.results[0].result["entry_time"] == "14:30"


def test_executor_applies_user_decision_to_switch_failed_ride_to_metro():
    executor = Executor(MockToolProvider())
    plan_snapshot = {
        "plan_id": "p_tree_ride_decision",
        "parsed": {"party_size": 2, "weather_context": {"risk_level": "high", "current": {"condition": "台风暴雨红色预警"}}},
        "timeline": [
            {
                "step_id": "t_001",
                "type": "transport",
                "time": "18:00-18:20",
                "title": "前往广州酒家",
                "transport_from_parent": {
                    "origin_name": "广东省博物馆",
                    "destination_name": "广州酒家·粤宴花城",
                    "recommended_mode": "taxi",
                    "options": [
                        {"mode": "taxi", "duration_minutes": 20, "distance_km": 4.5, "is_recommended": True},
                        {"mode": "metro", "duration_minutes": 28, "distance_km": 4.5, "is_recommended": False},
                    ],
                },
            }
        ],
    }

    result = executor.execute(
        ExecuteRequest(
            plan_id="p_tree_ride_decision",
            confirmed_steps=["t_001"],
            execution_decisions={"t_001": "switch_metro"},
        ),
        plan_snapshot,
    )

    assert result.status == "success"
    assert result.results[0].action == "self_transport"
    assert result.results[0].result["mode"] == "metro"
    assert result.decision_required == []


def test_executor_returns_decision_when_booking_slot_is_outside_step_window():
    executor = Executor(MockToolProvider())
    plan_snapshot = {
        "plan_id": "p_tree_meal_decision",
        "parsed": {"party_size": 2},
        "timeline": [
            {
                "step_id": "s_meal",
                "type": "meal",
                "time": "22:05-22:35",
                "title": "广州酒家·粤宴花城",
                "restaurant_id": "r_001",
            }
        ],
    }

    result = executor.execute(ExecuteRequest(plan_id="p_tree_meal_decision", confirmed_steps=["s_meal"]), plan_snapshot)

    assert result.status == "requires_decision"
    assert result.results == []
    assert result.summary.failed_count == 0
    assert result.summary.pending_count == 1
    assert result.decision_required[0].action == "reserve_restaurant"
    option_ids = {option["id"] for option in result.decision_required[0].options}
    assert "keep_retry" in option_ids
    assert any(option_id.startswith("use_slot:") for option_id in option_ids)


def test_executor_external_manual_navigation_is_partial_success():
    executor = Executor(MockToolProvider())
    plan_snapshot = {
        "plan_id": "p_external_manual",
        "parsed": {"party_size": 2},
        "timeline": [
            {
                "step_id": "s_ext_meal",
                "type": "meal",
                "time": "18:00-19:00",
                "title": "高德外部餐厅",
                "restaurant_id": "amap_B0TEST",
                "resource_source": "amap_around_v1",
                "external_action_mode": "manual_navigation",
                "external_contact_phone": "020-12345678",
                "address": "测试路 1 号",
                "location": "113.1,23.1",
            }
        ],
    }

    result = executor.execute(
        ExecuteRequest(plan_id="p_external_manual", confirmed_steps=["s_ext_meal"]),
        plan_snapshot,
    )

    assert result.status == "partial_success"
    assert result.summary.success_count == 0
    assert result.summary.pending_count == 1
    assert result.results[0].status == "manual_required"
    assert result.results[0].action == "external_navigation"
    assert "020-12345678" in result.results[0].result["detail"]
    assert "导航" in result.results[0].result["detail"]


def test_executor_executes_local_restaurant_and_activity_bookings():
    executor = Executor(MockToolProvider())
    plan_snapshot = {
        "plan_id": "p_local_execution",
        "parsed": {"party_size": 2},
        "timeline": [
            {
                "step_id": "s_meal",
                "type": "meal",
                "time": "17:30-18:30",
                "title": "广州酒家·粤宴花城",
                "restaurant_id": "r_001",
            },
            {
                "step_id": "s_activity",
                "type": "activity",
                "time": "14:30-16:00",
                "title": "广东省博物馆",
                "poi_id": "a_001",
            },
        ],
    }

    result = executor.execute(
        ExecuteRequest(plan_id="p_local_execution", confirmed_steps=["s_meal", "s_activity"]),
        plan_snapshot,
    )

    assert result.status == "success"
    assert [item.action for item in result.results] == ["reserve_restaurant", "book_activity_ticket"]
    assert result.summary.success_count == 2
    assert result.summary.failed_count == 0
    assert result.unsupported_actions == []
    assert result.results[0].result["order_id"].startswith("RES_")
    assert result.results[1].result["order_id"].startswith("TKT_")
