import pytest

from src.config import AgentConfig
from src.models import ParsedConstraint
from src.parser import IntentParser
from tests.fakes import FakeLLMClient


def test_parse_requires_llm_in_demo_mode():
    parser = IntentParser(None, AgentConfig())

    with pytest.raises(RuntimeError):
        parser.parse("今天下午和老婆孩子出去玩", {}, {"preferences": {}})


def test_parse_family_with_child_uses_llm():
    parser = IntentParser(FakeLLMClient(), AgentConfig())
    result = parser.parse("今天下午和老婆孩子出去玩，孩子5岁，老婆在减脂", {}, {"preferences": {}})

    assert result.scene_type == "family"
    assert result.party_size == 3
    assert any(member.role == "child" and member.age == 5 for member in result.members)
    assert "减脂" in result.diet_preferences
    assert result.start_time == "14:00"
    assert len(result.scene_analysis) >= 16
    assert {item.dimension for item in result.scene_analysis} >= {
        "party_composition",
        "time_window",
        "dietary_constraints",
        "risk_and_fallback",
    }


def test_parse_couple_scene_is_supported():
    parser = IntentParser(FakeLLMClient(), AgentConfig())
    result = parser.parse("想安排两个人的轻松约会，环境安静，晚餐后可以散步", {}, {"preferences": {}})

    assert result.scene_type == "couple"
    assert result.party_size == 2


def test_form_data_overrides_llm_values():
    parser = IntentParser(FakeLLMClient(), AgentConfig())
    result = parser.parse("带娃出去玩", {"start_time": "10:00", "party_size": 4}, {"preferences": {}})

    assert result.start_time == "10:00"
    assert result.party_size == 4


def test_default_form_context_does_not_hide_current_destination_anchor():
    parser = IntentParser(FakeLLMClient(), AgentConfig())
    result = parser.parse(
        "想去中山大学跟朋友聚聚",
        {
            "_explicit_fields": [],
            "target_date": "2026-05-15",
            "date_label": "明天",
            "weather_context": {"current": {}},
            "party_size": 4,
            "duration_hours": 5,
        },
        {"preferences": {}},
    )

    assert result.scene_type == "friends"
    assert result.destination_anchor == "中山大学"
    assert parser.last_parse_source == "llm"


def test_explicit_location_keeps_destination_anchor_separate():
    parser = IntentParser(FakeLLMClient(), AgentConfig())
    result = parser.parse(
        "想去中山大学跟朋友聚聚",
        {"_explicit_fields": ["location"], "location": "体育西"},
        {"preferences": {}},
    )

    assert result.location == "体育西"
    assert result.destination_anchor == "中山大学"


def test_area_outing_context_is_not_destination_anchor():
    parser = IntentParser(FakeLLMClient(), AgentConfig())

    result = parser.parse(
        "今天下午带孩子在广州天河出门玩，要吃晚饭，预算中等，优先亲子活动和健康餐厅。",
        {
            "_explicit_fields": ["location", "party_size", "start_time", "duration_hours"],
            "location": "珠江新城",
            "party_size": 3,
            "start_time": "14:00",
            "duration_hours": 5,
        },
        {"preferences": {}},
    )

    assert result.location == "珠江新城"
    assert result.destination_anchor is None


def test_district_casual_outing_is_not_destination_anchor():
    parser = IntentParser(FakeLLMClient(), AgentConfig())

    result = parser.parse(
        "朋友下午在番禺轻松逛逛，顺便吃饭",
        {
            "_explicit_fields": ["location", "start_time", "duration_hours"],
            "location": "番禺",
            "start_time": "14:00",
            "duration_hours": 5,
        },
        {"preferences": {}},
    )

    assert result.location == "番禺"
    assert result.destination_anchor is None


@pytest.mark.parametrize(
    ("raw_text", "expected_diet"),
    [
        ("出门随便逛逛，想吃拉面了", "拉面"),
        ("下午随便走走，想吃日料", "日料"),
        ("今天就近逛逛，想吃小面", "小面"),
        ("晚上朋友随便聚聚，想吃火锅", "火锅"),
        ("下班后逛一下，想吃烤肉", "烤肉"),
    ],
)
def test_explicit_food_craving_requests_matching_meal(raw_text, expected_diet):
    parser = IntentParser(FakeLLMClient(), AgentConfig())

    result = parser.parse(
        raw_text,
        {
            "_explicit_fields": ["start_time", "duration_hours", "location"],
            "location": "天河",
            "start_time": "14:00",
            "duration_hours": 4,
        },
        {"preferences": {}},
    )

    assert expected_diet in result.diet_preferences
    assert "dinner" in result.requested_meal_slots
    if "逛" in raw_text or "走走" in raw_text:
        assert "购物" in result.activity_preferences
    assert result.field_sources["diet_preferences"] == "raw_text"
    assert result.field_sources["requested_meal_slots"] == "raw_text"


def test_ramen_and_cafe_request_keeps_both_current_constraints():
    parser = IntentParser(FakeLLMClient(), AgentConfig())

    result = parser.parse(
        "想吃日式拉面，再找个咖啡馆坐坐",
        {
            "_explicit_fields": ["location", "target_date", "date_label", "system_time_context", "weather_context"],
            "location": "万博",
            "target_date": "2026-05-31",
            "date_label": "今天",
            "system_time_context": {"local_time": "14:41", "timezone": "Asia/Shanghai"},
            "weather_context": {"risk_level": "high", "activity_bias": {"prefer_indoor": True}},
        },
        {"preferences": {"activity": ["parent-child", "museum"]}},
    )

    assert result.diet_preferences == ["拉面"]
    assert result.activity_preferences == ["咖啡"]
    assert result.requested_meal_slots == ["dinner"]
    assert result.excluded_meal_slots == []
    assert result.field_sources["diet_preferences"] == "raw_text"
    assert result.field_sources["activity_preferences"] == "raw_text"
    assert result.field_sources["requested_meal_slots"] == "raw_text"


def test_unknown_food_cuisine_request_is_preserved_as_current_constraint():
    parser = IntentParser(FakeLLMClient(), AgentConfig())

    result = parser.parse(
        "下午随便逛逛，晚餐想吃秘鲁菜",
        {
            "_explicit_fields": ["location", "start_time", "duration_hours"],
            "location": "天河",
            "start_time": "14:00",
            "duration_hours": 5,
        },
        {"preferences": {"dietary": ["粤菜"]}},
    )

    assert result.diet_preferences == ["秘鲁菜"]
    assert result.requested_meal_slots == ["dinner"]
    assert result.field_sources["diet_preferences"] == "raw_text"
    assert result.field_sources["requested_meal_slots"] == "raw_text"


def test_raw_text_custom_activity_overrides_form_activity_preference():
    parser = IntentParser(FakeLLMClient(), AgentConfig())

    result = parser.parse(
        "朋友聚会想玩桌游",
        {
            "_explicit_fields": ["activity_preferences", "start_time", "duration_hours"],
            "activity_preferences": ["亲子"],
            "start_time": "14:00",
            "duration_hours": 4,
        },
        {"preferences": {"activity": ["博物馆"]}},
    )

    assert result.activity_preferences == ["桌游"]
    assert result.field_sources["activity_preferences"] == "raw_text"


@pytest.mark.parametrize(
    ("raw_text", "expected_activity"),
    [
        ("朋友下班后想唱KTV", "KTV"),
        ("下午想打台球放松一下", "台球"),
        ("周末想做陶艺手作", "手作"),
        ("朋友聚会想去电玩城", "电玩城"),
    ],
)
def test_raw_text_common_custom_activities_are_current_constraints(raw_text, expected_activity):
    parser = IntentParser(FakeLLMClient(), AgentConfig())

    result = parser.parse(
        raw_text,
        {
            "_explicit_fields": ["start_time", "duration_hours", "location"],
            "location": "天河",
            "start_time": "15:00",
            "duration_hours": 4,
        },
        {"preferences": {}},
    )

    assert expected_activity in result.activity_preferences
    assert result.field_sources["activity_preferences"] == "raw_text"


def test_single_person_form_context_prevents_spurious_family_scene():
    parser = IntentParser(FakeLLMClient(), AgentConfig())

    result = parser.parse(
        "出门随便逛逛，想吃拉面了",
        {
            "_explicit_fields": ["party_size", "start_time", "duration_hours"],
            "party_size": 1,
            "start_time": "14:00",
            "duration_hours": 4,
        },
        {"preferences": {}},
    )

    assert result.scene_type == "solo"
    assert [member.role for member in result.members] == ["self"]


def test_behavior_profile_does_not_override_current_prompt_scene():
    parser = IntentParser(FakeLLMClient(), AgentConfig())
    profile = {
        "preferences": {"scene_bias": "family", "activity": ["äº²å­"]},
        "behavior_profile": {
            "code": "SFNA",
            "type_name": "稳行策划型",
            "axes": [
                {"key": "social_energy", "label": "社交能量", "low_label": "安静独处", "high_label": "社交同行", "value": 80}
            ],
        },
    }

    result = parser._apply_defaults({"scene_type": "solo", "activity_preferences": ["coffee"]}, profile)
    result = parser._normalize_schema_values(result)

    assert result["scene_type"] == "solo"
    assert result["behavior_profile"]["code"] == "SFNA"


def test_normalizes_llm_schema_aliases():
    parser = IntentParser(FakeLLMClient(), AgentConfig())
    normalized = parser._normalize_schema_values(
        {
            "scene_type": "couple_outing",
            "budget_level": "moderate",
            "members": [{"role": "妻子"}, {"role": "孩子", "age": 5}],
            "special_requests": None,
        }
    )

    assert normalized["scene_type"] == "couple"
    assert normalized["budget_level"] == "medium"
    assert normalized["members"][0]["role"] == "spouse"
    assert normalized["members"][1]["role"] == "child"
    assert normalized["special_requests"] == []


def test_special_request_string_is_not_split_into_characters_before_inference():
    parser = IntentParser(FakeLLMClient(), AgentConfig())
    parsed = parser._infer_special_requests(
        {"special_requests": "可步行串联的路线", "field_sources": {}},
        "想安排一条可步行串联的路线，晚餐口味可以重一点",
    )

    assert parsed["special_requests"] == ["可步行串联的路线", "重口味", "步行串联"]


def test_walkable_route_request_is_inferred_from_current_text():
    parser = IntentParser(FakeLLMClient(), AgentConfig())
    parsed = parser._infer_special_requests(
        {"field_sources": {}},
        "想安排一条可步行串联的路线，晚餐口味可以重一点",
    )

    assert parsed["special_requests"] == ["重口味", "步行串联"]


def test_normalizes_scene_analysis_to_required_dimensions():
    parser = IntentParser(FakeLLMClient(), AgentConfig())
    normalized = parser._normalize_schema_values(
        {
            "scene_analysis": [
                {
                    "dimension": "party_composition",
                    "label": "party structure",
                    "signal": "2 adults and 1 child",
                    "priority": 90,
                }
            ]
        }
    )

    assert len(normalized["scene_analysis"]) >= 16
    assert normalized["scene_analysis"][0]["dimension"] == "party_composition"
    assert normalized["scene_analysis"][0]["priority"] == 90

def test_parse_explicit_no_meal_request_sets_exclusions():
    parser = IntentParser(FakeLLMClient(), AgentConfig())
    result = parser.parse("afternoon outing, no meal needed", {"start_time": "16:00", "duration_hours": 5}, {"preferences": {}})

    assert result.excluded_meal_slots == ["dinner", "lunch"]
    assert result.requested_meal_slots == []


def test_parse_lunch_and_skip_dinner_preferences():
    parser = IntentParser(FakeLLMClient(), AgentConfig())
    result = parser.parse("want lunch, skip dinner tonight", {"start_time": "10:30", "duration_hours": 8}, {"preferences": {}})

    assert result.requested_meal_slots == ["lunch"]
    assert result.excluded_meal_slots == ["dinner"]


def test_parse_dinner_after_walk_sets_dinner_request():
    parser = IntentParser(FakeLLMClient(), AgentConfig())
    result = parser.parse("dinner after walk", {"start_time": "17:00", "duration_hours": 4}, {"preferences": {}})

    assert result.requested_meal_slots == ["dinner"]


def test_parse_generic_meal_and_shopping_terms_are_current_constraints():
    parser = IntentParser(FakeLLMClient(), AgentConfig())
    result = parser.parse(
        "想在海珠吃饭以后逛街",
        {
            "_explicit_fields": ["location", "start_time", "duration_hours"],
            "location": "海珠",
            "start_time": "18:00",
            "duration_hours": 4,
        },
        {"preferences": {}},
    )

    assert "购物" in result.activity_preferences
    assert result.requested_meal_slots == ["dinner"]
    assert result.field_sources["activity_preferences"] == "raw_text"
    assert result.destination_anchor is None


def test_parse_no_meal_request_keeps_shopping_without_required_meal():
    parser = IntentParser(FakeLLMClient(), AgentConfig())
    result = parser.parse(
        "不吃饭，只想逛街",
        {
            "_explicit_fields": ["location", "start_time", "duration_hours"],
            "location": "海珠",
            "start_time": "18:00",
            "duration_hours": 3,
        },
        {"preferences": {}},
    )

    assert "购物" in result.activity_preferences
    assert result.requested_meal_slots == []
    assert result.excluded_meal_slots == ["dinner", "lunch"]


def test_parse_city_history_walk_meal_terms_are_current_constraints():
    parser = IntentParser(FakeLLMClient(), AgentConfig())
    result = parser.parse(
        "想走一条有城市感和历史感的路线，可以多走路，顺便吃饭",
        {
            "_explicit_fields": ["location", "start_time", "duration_hours"],
            "location": "海珠",
            "start_time": "14:00",
            "duration_hours": 6,
        },
        {"preferences": {"activity": ["亲子", "室内"]}},
    )

    assert result.activity_preferences == ["citywalk", "历史"]
    assert result.requested_meal_slots == ["dinner"]
    assert result.excluded_meal_slots == []
    assert "步行优先" in result.special_requests
    assert result.field_sources["activity_preferences"] == "raw_text"


def test_form_backed_parse_prefers_current_activity_over_profile_memory():
    parser = IntentParser(FakeLLMClient(), AgentConfig())
    profile = {
        "preferences": {
            "scene_bias": "friends",
            "activity": ["citywalk", "艺术", "酒吧"],
        }
    }

    result = parser.parse(
        "想安排朋友桌游或互动体验，再接一个附近的晚餐",
        {"_explicit_fields": ["party_size"], "party_size": 4},
        profile,
    )

    assert result.scene_type == "friends"
    assert result.activity_preferences == ["桌游", "互动体验"]
    assert result.requested_meal_slots == ["dinner"]
    assert result.field_sources["activity_preferences"] == "raw_text"
    assert result.destination_anchor is None


def test_form_backed_parse_preserves_heavy_dinner_preference_from_current_text():
    parser = IntentParser(FakeLLMClient(), AgentConfig())

    result = parser.parse(
        "想安排一条可步行串联的路线，晚餐口味可以重一点",
        {"_explicit_fields": ["location"], "location": "大学城"},
        {"preferences": {}},
    )

    assert result.requested_meal_slots == ["dinner"]
    assert "重口味" in result.special_requests
    assert result.field_sources["special_requests"] == "raw_text"


def test_profile_activity_fills_gap_only_when_current_text_has_no_activity():
    parser = IntentParser(FakeLLMClient(), AgentConfig())
    profile = {"preferences": {"scene_bias": "friends", "activity": ["citywalk", "艺术"]}}

    result = parser.parse(
        "想和朋友周末聚一聚",
        {"_explicit_fields": ["party_size"], "party_size": 4},
        profile,
    )

    assert result.activity_preferences == ["citywalk", "艺术"]
    assert result.field_sources["activity_preferences"] == "profile"


def test_clarification_gate_generates_patched_question_for_short_ambiguous_request():
    parser = IntentParser(FakeLLMClient(), AgentConfig())
    parsed = parser.parse("随便安排", {}, {"preferences": {}})

    questions = parser.missing_critical_fields(parsed, {})

    assert questions[0].id == "q_activity_direction"
    assert any(option.patch.get("activity_preferences") for option in questions[0].options)
    assert all(option.description for option in questions[0].options)
    assert questions[0].options[-1].custom_input
    assert questions[0].options[-1].placeholder


def test_clarification_gate_skips_already_answered_question():
    parser = IntentParser(FakeLLMClient(), AgentConfig())
    parsed = parser.parse("随便安排", {}, {"preferences": {}})

    questions = parser.missing_critical_fields(
        parsed,
        {"_clarification_answers": [{"question_id": "q_activity_direction", "value": "quiet_indoor"}]},
    )

    assert all(question.id != "q_activity_direction" for question in questions)


def test_clarification_gate_skips_repeated_answered_field_with_new_question_id():
    class RepeatedFieldLLM(FakeLLMClient):
        def parse_json(self, prompt: str, system: str = "") -> dict:
            if "planning_intent_clarification" in prompt:
                return {
                    "questions": [
                        {
                            "id": "q_activity_followup",
                            "field": "activity_preferences",
                            "question": "还要再确认一次活动方向吗？",
                            "options": [
                                {
                                    "value": "indoor",
                                    "label": "室内",
                                    "description": "继续追问已回答的活动方向",
                                    "patch": {"activity_preferences": ["室内"]},
                                },
                                {
                                    "value": "walk",
                                    "label": "漫步",
                                    "description": "继续追问已回答的活动方向",
                                    "patch": {"activity_preferences": ["漫步"]},
                                },
                            ],
                        }
                    ]
                }
            return super().parse_json(prompt, system)

    parser = IntentParser(RepeatedFieldLLM(), AgentConfig())
    parsed = parser.parse("闅忎究瀹夋帓", {}, {"preferences": {}})
    questions = parser.missing_critical_fields(
        parsed,
        {
            "location": "天河",
            "_clarification_answers": [
                {
                    "question_id": "q_activity_direction",
                    "field": "activity_preferences",
                    "value": "quiet_indoor",
                    "patch": {"activity_preferences": ["室内"], "special_requests": ["室内优先"]},
                }
            ],
        },
    )

    assert all(question.field != "activity_preferences" for question in questions)


def test_llm_generates_clarification_question_from_planning_uncertainty():
    class ClarificationLLM(FakeLLMClient):
        def parse_json(self, prompt: str, system: str = "") -> dict:
            if "planning_intent_clarification" in prompt:
                return {
                    "questions": [
                        {
                            "id": "q_specific_mood",
                            "field": "activity_preferences",
                            "question": "你刚才说得比较宽泛，这次更想先锁定哪种心情？",
                            "options": [
                                {
                                    "value": "quiet_indoor",
                                    "label": "安静室内",
                                    "description": "少晒少走路，以展览、咖啡和可坐下聊天的空间为主。",
                                    "patch": {"activity_preferences": ["展览", "咖啡"], "special_requests": ["室内优先"]},
                                },
                                {
                                    "value": "light_walk",
                                    "label": "轻松散步",
                                    "description": "保留户外感，但控制步行强度和路程长度。",
                                    "patch": {"activity_preferences": ["citywalk"], "special_requests": ["短距离动线"]},
                                }
                            ],
                        }
                    ]
                }
            return super().parse_json(prompt, system)

    parser = IntentParser(ClarificationLLM(), AgentConfig())
    parsed = parser.parse("随便安排", {}, {"preferences": {}})
    questions = parser.missing_critical_fields(parsed, {})

    assert questions[0].id == "q_specific_mood"
    assert questions[0].question == "你刚才说得比较宽泛，这次更想先锁定哪种心情？"
    assert questions[0].options[0].label == "安静室内"
    assert questions[0].options[0].patch == {"activity_preferences": ["展览", "咖啡"], "special_requests": ["室内优先"]}


def test_llm_restaurant_preference_question_is_skipped_when_cuisine_is_explicit():
    class RestaurantPreferenceLLM(FakeLLMClient):
        def parse_json(self, prompt: str, system: str = "") -> dict:
            if "planning_intent_clarification" in prompt:
                return {
                    "questions": [
                        {
                            "id": "q_indian_restaurant_preference",
                            "field": "special_requests",
                            "question": "晚餐的印度菜餐厅有特定偏好吗？",
                            "options": [
                                {
                                    "value": "any_indian",
                                    "label": "任意印度餐厅",
                                    "description": "就近选择评分不错的印度餐厅。",
                                    "patch": {"special_requests": ["任意印度餐厅"]},
                                    "recommended": True,
                                },
                                {
                                    "value": "atmosphere",
                                    "label": "环境偏好",
                                    "description": "优先安静或适合拍照的餐厅。",
                                    "patch": {"special_requests": ["环境舒适的印度餐厅"]},
                                },
                            ],
                        }
                    ]
                }
            return super().parse_json(prompt, system)

    parser = IntentParser(RestaurantPreferenceLLM(), AgentConfig())
    parsed = parser.parse("天河晚餐想吃印度菜，任意印度餐厅都可以", {"location": "天河", "start_time": "18:00"}, {"preferences": {}})
    questions = parser.missing_critical_fields(parsed, {"location": "天河", "start_time": "18:00"})

    assert parsed.diet_preferences == ["印度菜"]
    assert parsed.requested_meal_slots == ["dinner"]
    assert questions == []


def test_llm_clarification_falls_back_to_presets_on_invalid_payload():
    class BrokenClarificationLLM(FakeLLMClient):
        def parse_json(self, prompt: str, system: str = "") -> dict:
            if "planning_intent_clarification" in prompt:
                return {"questions": [{"id": "unknown", "options": []}]}
            return super().parse_json(prompt, system)

    parser = IntentParser(BrokenClarificationLLM(), AgentConfig())
    parsed = parser.parse("随便安排", {}, {"preferences": {}})
    questions = parser.missing_critical_fields(parsed, {})

    assert questions[0].id == "q_activity_direction"
    assert questions[0].question == "这次更想偏向哪类安排？"


def test_llm_clarification_questions_are_filtered_by_rule_priority_and_limit():
    class MultiQuestionLLM(FakeLLMClient):
        def parse_json(self, prompt: str, system: str = "") -> dict:
            if "planning_intent_clarification" in prompt:
                base_options = [
                    {"value": "a", "label": "选项A", "description": "方向 A。", "patch": {"special_requests": ["方向A"]}},
                    {"value": "b", "label": "选项B", "description": "方向 B。", "patch": {"special_requests": ["方向B"]}},
                ]
                return {
                    "questions": [
                        {"id": "q_one", "field": "special_requests", "question": "问题一？", "options": base_options},
                        {"id": "q_two", "field": "special_requests", "question": "问题二？", "options": base_options},
                        {"id": "q_three", "field": "special_requests", "question": "问题三？", "options": base_options},
                    ]
                }
            return super().parse_json(prompt, system)

    parser = IntentParser(MultiQuestionLLM(), AgentConfig())
    parsed = parser.parse("随便安排", {}, {"preferences": {}})
    questions = parser.missing_critical_fields(parsed, {})

    assert [question.id for question in questions] == ["q_activity_direction", "q_one"]


def test_llm_clarification_patch_filters_invalid_enum_values():
    parser = IntentParser(None, AgentConfig())

    patch = parser._sanitize_llm_patch(
        {
            "scene_type": "cultural",
            "budget_level": "premium",
            "party_size": "2",
            "max_distance_km": "6",
            "requested_meal_slots": ["brunch", "dinner"],
        }
    )

    assert "scene_type" not in patch
    assert patch["budget_level"] == "high"
    assert patch["party_size"] == 2
    assert patch["max_distance_km"] == 6
    assert patch["requested_meal_slots"] == ["dinner"]


def test_invalid_clarification_form_patch_does_not_break_parse():
    class MinimalLLM(FakeLLMClient):
        def parse_json(self, prompt: str, system: str = "") -> dict:
            if "Extract structured constraints" in prompt:
                return {
                    "raw_text": "随便安排",
                    "activity_preferences": ["展览"],
                    "scene_type": None,
                    "budget_level": None,
                }
            return super().parse_json(prompt, system)

    parser = IntentParser(MinimalLLM(), AgentConfig())
    parsed = parser.parse(
        "随便安排",
        {
            "_explicit_fields": ["scene_type", "budget_level", "activity_preferences"],
            "scene_type": "cultural",
            "budget_level": "luxury",
            "activity_preferences": ["展览"],
        },
        {"preferences": {}},
    )

    assert parsed.scene_type is None
    assert parsed.budget_level is None
    assert parsed.activity_preferences == ["展览"]


def test_rule_clarification_prioritizes_first_round_to_three_questions():
    parser = IntentParser(None, AgentConfig())
    parsed = ParsedConstraint(raw_text="周末出去玩顺便吃饭", requested_meal_slots=["dinner"])

    questions = parser.missing_critical_fields(
        parsed,
        {},
        {"budget_divergent": True, "resource_gap": True, "resource_label": "桌游"},
    )

    assert [question.id for question in questions] == ["q_activity_direction", "q_scene_type", "q_meal_priority"]
    assert questions[0].reason
    assert any(option.recommended for option in questions[0].options)
    assert all(any(option.custom_input for option in question.options) for question in questions)


def test_relaxed_half_day_without_meal_preference_asks_meal_coverage():
    parser = IntentParser(None, AgentConfig())
    parsed = ParsedConstraint(
        raw_text="想一个人安静放松半天，找座位宽松、适合阅读的咖啡馆",
        scene_type="solo",
        party_size=1,
        activity_preferences=["咖啡", "阅读"],
        start_time="14:00",
        duration_hours=5,
        field_sources={"scene_type": "raw_text", "activity_preferences": "raw_text"},
    )

    questions = parser.missing_critical_fields(parsed, {})

    assert [question.id for question in questions] == ["q_meal_coverage"]
    assert questions[0].field == "requested_meal_slots"
    assert questions[0].options[0].patch == {"excluded_meal_slots": ["dinner"]}
    assert questions[0].options[0].recommended is True


def test_resource_gap_moves_to_second_round_when_clipped():
    parser = IntentParser(None, AgentConfig())
    parsed = ParsedConstraint(raw_text="周末出去玩顺便吃饭", requested_meal_slots=["dinner"])

    questions = parser.missing_critical_fields(
        parsed,
        {
            "_clarification_round": 1,
            "_clarification_answers": [
                {"question_id": "q_activity_direction", "field": "activity_preferences", "patch": {"activity_preferences": ["展览"]}},
                {"question_id": "q_scene_type", "field": "scene_type", "patch": {"scene_type": "friends"}},
                {"question_id": "q_meal_priority", "field": "diet_preferences", "patch": {"diet_preferences": ["清淡"]}},
            ],
        },
        {"resource_gap": True, "resource_label": "桌游"},
    )

    assert [question.id for question in questions] == ["q_resource_relaxation"]
    assert questions[0].reason.startswith("桌游")


def test_high_weather_risk_triggers_weather_question_only_when_unhandled():
    parser = IntentParser(None, AgentConfig())
    parsed = ParsedConstraint(
        raw_text="想看展",
        activity_preferences=["展览"],
        field_sources={"activity_preferences": "raw_text"},
        weather_context={"risk_level": "high"},
    )

    questions = parser.missing_critical_fields(parsed, {})

    assert [question.id for question in questions] == ["q_weather_preference"]


def test_missing_location_does_not_trigger_clarification_by_itself():
    parser = IntentParser(None, AgentConfig())
    parsed = ParsedConstraint(
        raw_text="想看展",
        district="all",
        activity_preferences=["展览"],
        field_sources={"activity_preferences": "raw_text"},
    )

    questions = parser.missing_critical_fields(parsed, {})

    assert all(question.id != "q_location" for question in questions)
