from __future__ import annotations

import json
import re
from typing import Any

from .config import AgentConfig
from .llm import LLMClient
from .models import (
    SCENE_ANALYSIS_DIRECTIONS,
    ClarificationQuestion,
    ParsedConstraint,
    QuestionOption,
    default_scene_analysis,
)


SYSTEM_PROMPT = (
    "You are an intent parser for a weekend planning agent. "
    "Return only strict JSON matching the requested schema."
)

FOOD_PREFERENCE_ALIASES = (
    ("拉面", ("拉面", "ramen", "日式拉面")),
    ("小面", ("小面", "重庆小面")),
    ("日料", ("日料", "日本料理", "寿司", "居酒屋", "刺身")),
    ("寿司", ("寿司", "日本料理")),
    ("火锅", ("火锅", "涮锅", "牛肉火锅", "小火锅")),
    ("烤肉", ("烤肉", "烧肉", "韩式烤肉")),
    ("烧烤", ("烧烤", "串烧", "烤串")),
    ("韩餐", ("韩餐", "韩国料理", "韩式", "韩料", "部队锅", "石锅拌饭")),
    ("泰餐", ("泰餐", "泰国菜", "泰式", "东南亚菜", "越南菜")),
    ("印度菜", ("印度菜", "印度餐厅", "印度料理", "印度风味", "indian")),
    ("西餐", ("西餐", "外国餐厅", "牛排", "意式", "披萨")),
    ("素食", ("素食", "素菜", "植物基", "轻素")),
    ("粤菜", ("粤菜", "广府菜", "早茶", "点心")),
    ("茶餐厅", ("茶餐厅", "港式茶餐厅", "冰室")),
    ("川菜", ("川菜", "四川菜", "麻辣", "重口味")),
    ("湘菜", ("湘菜", "湖南菜", "小炒黄牛肉")),
    ("快餐", ("快餐", "汉堡", "麦当劳", "肯德基", "kfc")),
    ("轻食", ("轻食", "沙拉", "三明治", "低卡餐")),
)


class IntentParser:
    def __init__(self, llm_client: LLMClient | None, agent_config: AgentConfig):
        self.llm_client = llm_client
        self.agent_config = agent_config
        self.last_parse_source = "llm"

    def parse(self, raw_text: str, form_data: dict[str, Any], profile: dict) -> ParsedConstraint:
        if self._has_confirmed_form_data(form_data, raw_text):
            self.last_parse_source = "form"
            parsed = {"raw_text": raw_text, "field_sources": {"raw_text": "raw_text"}}
            parsed = self._infer_current_text_constraints(parsed, raw_text)
            parsed = self._infer_special_requests(parsed, raw_text)
            parsed = self._merge_form_data(parsed, form_data)
            parsed = self._infer_meal_preferences(parsed, raw_text)
            parsed = self._apply_defaults(parsed, profile)
            parsed = self._normalize_schema_values(parsed)
            return ParsedConstraint.model_validate(parsed)

        self.last_parse_source = "llm"
        if not self.llm_client:
            raise RuntimeError("Demo AI mode requires a configured LLM client for intent parsing.")

        parsed = self._parse_with_llm(raw_text, form_data, profile)
        parsed["raw_text"] = raw_text
        parsed.setdefault("field_sources", {"raw_text": "raw_text"})
        merged = self._infer_current_text_constraints(parsed, raw_text)
        merged = self._infer_special_requests(merged, raw_text)
        merged = self._merge_form_data(merged, form_data)
        merged = self._infer_meal_preferences(merged, raw_text)
        merged = self._apply_defaults(merged, profile)
        merged = self._normalize_schema_values(merged)
        return ParsedConstraint.model_validate(merged)

    def _has_confirmed_form_data(self, form_data: dict[str, Any], raw_text: str = "") -> bool:
        form_data = form_data or {}
        if str(raw_text or "").strip():
            return False
        explicit_fields = form_data.get("_explicit_fields")
        if isinstance(explicit_fields, list):
            intent_fields = {
                "location",
                "party_size",
                "start_time",
                "duration_hours",
                "max_distance_km",
                "budget_level",
                "diet_preferences",
                "activity_preferences",
                "time_pressure",
            }
            return any(str(field).strip() in intent_fields for field in explicit_fields)
        return any(value not in (None, "", []) for key, value in form_data.items() if not str(key).startswith("_"))

    def _infer_current_text_constraints(self, parsed: dict, raw_text: str) -> dict:
        text = str(raw_text or "").lower()
        field_sources = parsed.setdefault("field_sources", {})
        explicit_scene = None
        if text:
            if any(token in text for token in ("family", "parent", "kid", "child", "亲子", "孩子", "家人")):
                explicit_scene = "family"
            elif any(token in text for token in ("friend", "friends", "colleague", "朋友", "同事", "聚会")):
                explicit_scene = "friends"
            elif any(token in text for token in ("couple", "date", "dating", "约会", "情侣", "两人")):
                explicit_scene = "couple"
            elif any(token in text for token in ("solo", "alone", "一个人", "独自")):
                explicit_scene = "solo"
        original_text = str(raw_text or "")
        if not explicit_scene:
            if any(token in original_text for token in ("\u670b\u53cb", "\u540c\u4e8b", "\u805a\u805a", "\u805a\u4f1a")):
                explicit_scene = "friends"
            elif any(token in original_text for token in ("\u4eb2\u5b50", "\u5b69\u5b50", "\u5bb6\u4eba")):
                explicit_scene = "family"
            elif any(token in original_text for token in ("\u7ea6\u4f1a", "\u60c5\u4fa3", "\u4e24\u4e2a\u4eba")):
                explicit_scene = "couple"
            elif any(token in original_text for token in ("\u4e00\u4e2a\u4eba", "\u72ec\u81ea")):
                explicit_scene = "solo"
        if not explicit_scene:
            if any(token in original_text for token in ("朋友", "同事", "聚聚", "聚会")):
                explicit_scene = "friends"
            elif any(token in original_text for token in ("亲子", "孩子", "家人")):
                explicit_scene = "family"
            elif any(token in original_text for token in ("约会", "情侣", "两个人")):
                explicit_scene = "couple"
            elif any(token in original_text for token in ("一个人", "独自")):
                explicit_scene = "solo"
        if explicit_scene:
            parsed["scene_type"] = explicit_scene
            field_sources["scene_type"] = "raw_text"
        activities = self._infer_activity_preferences(original_text)
        if activities:
            parsed["activity_preferences"] = activities
            field_sources["activity_preferences"] = "raw_text"
        anchor = self._infer_destination_anchor(original_text)
        if anchor:
            parsed["destination_anchor"] = anchor
            field_sources["destination_anchor"] = "raw_text"
        return parsed

    def _infer_activity_preferences(self, raw_text: str) -> list[str]:
        lowered = str(raw_text or "").lower()
        aliases = (
            ("桌游", ("桌游", "board game", "boardgame")),
            ("KTV", ("ktv", "k歌", "唱歌", "唱k")),
            ("台球", ("台球", "桌球", " billiards", "pool hall")),
            ("保龄球", ("保龄球", "bowling")),
            ("手作", ("手作", "手工", "陶艺", "diy")),
            ("电玩城", ("电玩城", "街机", "电玩")),
            ("互动体验", ("互动体验", "互动", "体验馆")),
            ("密室", ("密室", "密室逃脱")),
            ("剧本杀", ("剧本杀",)),
            ("游戏", ("游戏", "主机游戏", "电玩")),
            ("咖啡", ("咖啡馆", "咖啡店", "咖啡厅", "喝咖啡", "咖啡坐坐", "找个咖啡", "coffee", "cafe")),
            ("citywalk", ("城市感", "城市漫步", "citywalk", "city walk", "街区感", "老城", "街巷", "步行街", "商业街")),
            ("历史", ("历史感", "历史", "历史建筑", "老建筑", "文化", "岭南文化", "博物馆", "古村", "宗祠")),
            ("购物", ("逛街", "逛逛街", "逛逛", "逛一下", "随便逛", "走走", "随便走走", "购物", "商场", "步行街", "商业街", "shopping", "mall")),
        )
        activities = []
        for canonical, terms in aliases:
            if any(term.lower() in lowered for term in terms) and canonical not in activities:
                activities.append(canonical)
        return activities

    def _infer_destination_anchor(self, raw_text: str) -> str | None:
        text = str(raw_text or "").strip()
        if not text:
            return None
        for name in ("\u4e2d\u5c71\u5927\u5b66", "\u5e7f\u5dde\u5854", "\u5317\u4eac\u8def", "\u73e0\u6c5f\u65b0\u57ce", "\u5929\u6cb3\u57ce", "\u5e7f\u4e1c\u7701\u535a\u7269\u9986"):
            if name in text:
                return name
        for pattern in (
            "(?:\u60f3\u53bb|\u8981\u53bb|\u53bb|\u5230|\u5728)([^，。,.!?！？]{2,24}?)(?:\u8ddf|\u548c|\u4e0e|\u805a|\u73a9|\u901b|\u5403|\u89c1|$)",
            "([^，。,.!?！？]{2,24}?)(?:\u9644\u8fd1|\u5468\u8fb9)",
        ):
            match = re.search(pattern, text)
            if not match:
                continue
            candidate = match.group(1).strip(" \u7684\u4e86\u5427\u5440\u5462")
            if self._is_valid_destination_anchor(candidate):
                return candidate
        for name in ("中山大学", "广州塔", "北京路", "珠江新城", "天河城", "广东省博物馆"):
            if name in text:
                return name
        for pattern in (
            r"(?:想去|要去|去|到|在)([^，。,.!?！？]{2,24}?)(?:跟|和|与|聚|玩|逛|吃|见|$)",
            r"([^，。,.!?！？]{2,24}?)(?:附近|周边)",
        ):
            match = re.search(pattern, text)
            if not match:
                continue
            candidate = match.group(1).strip(" 的了吧呀呢")
            if self._is_valid_destination_anchor(candidate):
                return candidate
        return None

    def _is_valid_destination_anchor(self, candidate: str) -> bool:
        text = str(candidate or "").strip()
        return bool(text) and text not in {"朋友", "家人", "同事"} and not self._looks_like_area_only_anchor(text) and not self._looks_like_connector_anchor(text)

    def _looks_like_connector_anchor(self, candidate: str) -> bool:
        text = str(candidate or "").strip()
        if any(token in text for token in ("安排", "活动", "吃", "逛", "半天", "一天", "出门", "轻松")):
            return True
        if self._contains_area_token(text) and not self._contains_venue_token(text):
            return True
        return text in {"再接一个", "接一个", "再安排一个", "安排一个"} or text.startswith("再接")

    def _looks_like_area_only_anchor(self, candidate: str) -> bool:
        text = str(candidate or "").strip().lower()
        if text in {"广州", "广州市"}:
            return True
        return text in {"天河", "天河区", "tianhe", "越秀", "越秀区", "yuexiu", "番禺", "番禺区", "panyu", "海珠", "海珠区", "haizhu", "白云", "白云区", "baiyun"}

    def _contains_area_token(self, candidate: str) -> bool:
        text = str(candidate or "").strip().lower()
        return any(token in text for token in ("广州", "广州市", "天河", "tianhe", "越秀", "yuexiu", "番禺", "panyu", "海珠", "haizhu", "白云", "baiyun"))

    def _contains_venue_token(self, candidate: str) -> bool:
        text = str(candidate or "").strip()
        return any(token in text for token in ("大学", "塔", "路", "城", "广场", "万达", "博物馆", "剧院", "公园", "餐厅", "饭店", "店", "馆", "mall"))

    def _infer_meal_preferences(self, parsed: dict, raw_text: str) -> dict:
        text = str(raw_text or "").lower()
        field_sources = parsed.setdefault("field_sources", {})
        requested = set(parsed.get("requested_meal_slots") or [])
        excluded = set(parsed.get("excluded_meal_slots") or [])
        food_preferences = self._infer_food_preferences(raw_text)
        no_meal_requested = any(token in text for token in ("不用吃饭", "不吃饭", "不安排就餐", "不需要就餐", "不需要吃饭", "no meal", "skip meal"))
        if food_preferences:
            current_diets = parsed.get("diet_preferences") or []
            if field_sources.get("diet_preferences") not in {"raw_text", "form"}:
                current_diets = []
            parsed["diet_preferences"] = self._dedupe_list([*food_preferences, *current_diets])
            field_sources["diet_preferences"] = "raw_text"

        if no_meal_requested:
            excluded.update({"lunch", "dinner"})
        if any(token in text for token in ("午餐", "午饭", "中午吃", "中午想吃")):
            requested.add("lunch")
        if any(token in text for token in ("晚餐", "晚饭", "晚饭后", "晚餐后", "晚上吃", "晚点吃饭")):
            requested.add("dinner")
        if any(token in text for token in ("不吃午饭", "不要午饭", "不要午餐", "不安排午餐")):
            excluded.add("lunch")
        if any(token in text for token in ("不吃晚饭", "不要晚饭", "不要晚餐", "不安排晚餐")):
            excluded.add("dinner")

        if no_meal_requested:
            excluded.update({"lunch", "dinner"})

        lunch_positive = ("午餐", "午饭", "中午吃", "中午想吃", "lunch")
        dinner_positive = ("晚餐", "晚饭", "晚饭后", "晚餐后", "晚上吃", "dinner", "supper")
        lunch_negative = ("不吃午饭", "不要午饭", "不要午餐", "不安排午餐", "skip lunch", "no lunch")
        dinner_negative = ("不吃晚饭", "不要晚饭", "不要晚餐", "不安排晚餐", "skip dinner", "no dinner")

        if any(token in text for token in lunch_positive):
            requested.add("lunch")
        if any(token in text for token in dinner_positive):
            requested.add("dinner")
        if any(token in text for token in lunch_negative):
            excluded.add("lunch")
        if any(token in text for token in dinner_negative):
            excluded.add("dinner")

        generic_meal = ("吃饭", "吃个饭", "吃顿饭", "顺便吃饭", "就餐", "用餐", "正餐", "meal")
        if food_preferences and not no_meal_requested:
            if not any(token in text for token in lunch_negative):
                excluded.discard("lunch")
            if not any(token in text for token in dinner_negative):
                excluded.discard("dinner")
        if (any(token in text for token in generic_meal) or food_preferences) and not requested and not no_meal_requested:
            inferred = self._meal_slots_for_window(parsed.get("start_time"), parsed.get("duration_hours"))
            if inferred:
                requested.update(inferred)
            else:
                system_context = parsed.get("system_time_context") if isinstance(parsed.get("system_time_context"), dict) else {}
                start = (
                    self._clock_to_minutes(parsed.get("start_time"))
                    or self._clock_to_minutes(system_context.get("local_time"))
                    or self._clock_to_minutes(self.agent_config.default_start_time)
                )
                requested.add("dinner" if start is not None and start >= 14 * 60 else "lunch")

        requested.difference_update(excluded)
        parsed["requested_meal_slots"] = sorted(requested)
        parsed["excluded_meal_slots"] = sorted(excluded)
        if requested:
            field_sources["requested_meal_slots"] = "raw_text"
        if excluded:
            field_sources["excluded_meal_slots"] = "raw_text"
        return parsed

    def _infer_food_preferences(self, raw_text: str) -> list[str]:
        text = str(raw_text or "").lower()
        if not text:
            return []
        if any(token in text for token in ("不用吃饭", "不吃饭", "不安排就餐", "不需要就餐", "不需要吃饭", "no meal", "skip meal")):
            return []
        found: list[str] = []
        for canonical, aliases in FOOD_PREFERENCE_ALIASES:
            for alias in aliases:
                normalized = alias.lower()
                if normalized in text and not self._food_alias_negated(text, normalized):
                    found.append(canonical)
                    break
        for cuisine in self._freeform_food_preferences(text):
            if not self._food_alias_negated(text, cuisine.lower()):
                found.append(cuisine)
        return self._dedupe_list(found)

    def _freeform_food_preferences(self, text: str) -> list[str]:
        found: list[str] = []
        stop_chars = "，。,.!！?？；;、和再去到后前"
        for match in re.finditer(r"(?:想吃|吃点|吃个|吃顿|来点|安排|尝尝|试试)\s*([^，。,.!！?？；;、]{1,12})", text):
            value = match.group(1).strip()
            for char in stop_chars:
                value = value.split(char, 1)[0].strip()
            if not value or value in {"饭", "吃饭", "晚餐", "午餐", "正餐", "东西", "一点"}:
                continue
            if not any(token in value for token in ("菜", "餐", "料理", "火锅", "烤肉", "烧烤", "拉面", "寿司", "小面", "素食")):
                continue
            lowered = value.lower()
            if any(
                lowered == str(alias).lower() or str(alias).lower() in lowered
                for _, aliases in FOOD_PREFERENCE_ALIASES
                for alias in aliases
            ):
                continue
            found.append(value)
        return found

    def _food_alias_negated(self, text: str, alias: str) -> bool:
        start = text.find(alias)
        if start < 0:
            return False
        prefix = text[max(0, start - 6):start]
        return any(token in prefix for token in ("不想", "不要", "不吃", "别吃", "避开", "排除", "不安排"))

    def _dedupe_list(self, values: list[Any]) -> list[Any]:
        deduped: list[Any] = []
        for value in values:
            if value in (None, "") or value in deduped:
                continue
            deduped.append(value)
        return deduped

    def _meal_slots_for_window(self, start_time: Any, duration_hours: Any) -> list[str]:
        start = self._clock_to_minutes(start_time)
        if start is None:
            return []
        try:
            duration_minutes = int(float(duration_hours or 0) * 60)
        except (TypeError, ValueError):
            duration_minutes = 0
        end = start + max(duration_minutes, 90)
        slots = []
        for slot, (slot_start, slot_end) in {
            "lunch": (11 * 60 + 30, 13 * 60 + 30),
            "dinner": (17 * 60 + 30, 20 * 60),
        }.items():
            if max(start, slot_start) <= min(end, slot_end):
                slots.append(slot)
        return slots

    def _clock_to_minutes(self, value: Any) -> int | None:
        text = str(value or "").strip()
        match = re.match(r"^(\d{1,2}):(\d{2})$", text)
        if not match:
            return None
        return (int(match.group(1)) % 24) * 60 + max(0, min(59, int(match.group(2))))

    def _infer_special_requests(self, parsed: dict, raw_text: str) -> dict:
        text = str(raw_text or "")
        existing = parsed.get("special_requests") or []
        if isinstance(existing, str):
            existing = [existing]
        requests = [str(item).strip() for item in existing if str(item).strip()]
        inferred: list[str] = []
        if any(token in text for token in ("重口味", "口味重", "重一点", "辣一点", "能吃辣")):
            inferred.append("重口味")
        if any(token in text for token in ("清淡", "淡一点", "少油", "少盐")):
            inferred.append("清淡")
        if any(token in text for token in ("少排队", "排队短", "不要排队", "少等位")):
            inferred.append("少排队")
        if any(token in text for token in ("可步行串联", "步行串联", "步行可达", "尽量步行")):
            inferred.append("步行串联")
        if any(token in text for token in ("多走路", "可以多走路", "愿意走路", "多步行")):
            inferred.append("步行优先")
        if any(token in text for token in ("室内优先", "优先室内", "安排室内")):
            inferred.append("室内优先")
        if any(token in text for token in ("室外优先", "优先室外", "安排室外")):
            inferred.append("室外优先")
        merged = list(dict.fromkeys([*requests, *inferred]))
        if merged:
            parsed["special_requests"] = merged
            parsed.setdefault("field_sources", {})["special_requests"] = "raw_text"
        return parsed

    def missing_critical_fields(
        self,
        constraint: ParsedConstraint,
        form_data: dict[str, Any] | None = None,
        resource_context: dict[str, Any] | None = None,
    ) -> list[ClarificationQuestion]:
        answered = self._answered_question_ids(form_data)
        answered_fields = self._answered_clarification_fields(form_data)
        round_index = self._clarification_round(form_data)
        if round_index >= 2:
            return []
        rule_questions = self._preset_clarification_questions(constraint, form_data, answered, answered_fields, resource_context)
        llm_questions = self._llm_generate_clarification_questions(constraint, form_data, answered, answered_fields)
        questions = self._merge_rule_and_llm_questions(rule_questions, llm_questions)
        if round_index >= 1:
            resource_questions = [question for question in questions if question.id == "q_resource_relaxation"]
            questions = resource_questions or questions
        limited = self._rank_and_limit_clarification_questions(questions, limit=1 if round_index >= 1 else 3)
        return [self._ensure_custom_input_option(question) for question in limited]

    def _preset_clarification_questions(
        self,
        constraint: ParsedConstraint,
        form_data: dict[str, Any] | None,
        answered: set[str],
        answered_fields: set[str],
        resource_context: dict[str, Any] | None = None,
    ) -> list[ClarificationQuestion]:
        questions: list[ClarificationQuestion] = []
        if self._needs_activity_clarification(constraint) and "q_activity_direction" not in answered and "activity_preferences" not in answered_fields:
            questions.append(self._activity_question())
        if self._needs_scene_clarification(constraint, form_data) and "q_scene_type" not in answered and "scene_type" not in answered_fields:
            questions.append(self._scene_question())
        if self._needs_meal_clarification(constraint) and "q_meal_priority" not in answered and "diet_preferences" not in answered_fields:
            questions.append(self._meal_question())
        if self._needs_meal_coverage_clarification(constraint) and "q_meal_coverage" not in answered and not {"requested_meal_slots", "excluded_meal_slots"} & answered_fields:
            questions.append(self._meal_coverage_question(constraint))
        if self._needs_weather_clarification(constraint) and "q_weather_preference" not in answered and "special_requests" not in answered_fields:
            questions.append(self._weather_question())
        if self._needs_budget_clarification(constraint, resource_context) and "q_budget_level" not in answered and "budget_level" not in answered_fields:
            questions.append(self._budget_question())
        if self._needs_resource_relaxation(resource_context) and "q_resource_relaxation" not in answered:
            questions.append(self._resource_relaxation_question(resource_context or {}))
        return questions

    def _llm_generate_clarification_questions(
        self,
        constraint: ParsedConstraint,
        form_data: dict[str, Any] | None,
        answered: set[str],
        answered_fields: set[str],
    ) -> list[ClarificationQuestion]:
        if not self.llm_client:
            return []
        try:
            payload = self.llm_client.parse_json(
                self._build_clarification_prompt(constraint, form_data, answered, answered_fields),
                "You are a planning agent doing pre-generation intent alignment. Return strict JSON only.",
            )
            questions = self._normalize_llm_clarification_payload(payload, answered, answered_fields)
            return [
                question
                for question in questions
                if not self._is_redundant_restaurant_preference_question(question, constraint)
            ]
        except Exception:
            return []

    def _is_redundant_restaurant_preference_question(self, question: ClarificationQuestion, constraint: ParsedConstraint) -> bool:
        if question.field not in {"special_requests", "diet_preferences"}:
            return False
        if not constraint.diet_preferences or not constraint.requested_meal_slots:
            return False
        text = " ".join(
            [
                question.id,
                question.question,
                question.reason,
                *[option.label for option in question.options],
                *[option.description for option in question.options],
            ]
        ).lower()
        restaurant_signals = ("restaurant", "餐厅", "菜系", "口味", "环境偏好", "特定")
        return any(signal in text for signal in restaurant_signals)

    def _merge_rule_and_llm_questions(
        self,
        rule_questions: list[ClarificationQuestion],
        llm_questions: list[ClarificationQuestion],
    ) -> list[ClarificationQuestion]:
        rule_by_field = {question.field: question for question in rule_questions}
        merged_by_field: dict[str, ClarificationQuestion] = {}
        for question in llm_questions:
            if question.field in rule_by_field:
                merged_by_field[self._clarification_dedupe_key(question)] = self._with_rule_metadata(question, rule_by_field[question.field])
        for question in rule_questions:
            merged_by_field.setdefault(self._clarification_dedupe_key(question), question)
        for question in llm_questions:
            merged_by_field.setdefault(self._clarification_dedupe_key(question), question)
        return list(merged_by_field.values())

    def _with_rule_metadata(self, question: ClarificationQuestion, rule_question: ClarificationQuestion) -> ClarificationQuestion:
        data = question.model_dump(mode="python")
        if not data.get("reason"):
            data["reason"] = rule_question.reason
        if not any(option.get("recommended") for option in data.get("options", [])):
            recommended_value = next((option.value for option in rule_question.options if option.recommended), "")
            for option in data.get("options", []):
                if option.get("value") == recommended_value:
                    option["recommended"] = True
                    break
        return ClarificationQuestion.model_validate(data)

    def _rank_and_limit_clarification_questions(self, questions: list[ClarificationQuestion], limit: int) -> list[ClarificationQuestion]:
        deduped: dict[str, ClarificationQuestion] = {}
        for question in questions:
            key = self._clarification_dedupe_key(question)
            if key not in deduped:
                deduped[key] = question
        ordered = sorted(deduped.values(), key=lambda question: self._clarification_priority(question))
        return ordered[:limit]

    def _clarification_dedupe_key(self, question: ClarificationQuestion) -> str:
        if question.id == "q_resource_relaxation":
            return question.id
        return question.field

    def _clarification_priority(self, question: ClarificationQuestion) -> int:
        by_id = {
            "q_activity_direction": 10,
            "q_scene_type": 20,
            "q_meal_priority": 30,
            "q_meal_coverage": 35,
            "q_weather_preference": 40,
            "q_budget_level": 50,
            "q_resource_relaxation": 60,
        }
        by_field = {
            "activity_preferences": 10,
            "scene_type": 20,
            "diet_preferences": 30,
            "special_requests": 40,
            "budget_level": 50,
        }
        return by_id.get(question.id, by_field.get(question.field, 90))

    def _ensure_custom_input_option(self, question: ClarificationQuestion) -> ClarificationQuestion:
        if any(option.custom_input for option in question.options):
            return question
        data = question.model_dump(mode="python")
        data["options"] = [
            *data.get("options", []),
            QuestionOption(
                value="custom_input",
                label="自定义输入",
                description="输入自己的答案，不局限于上面的选项。",
                custom_input=True,
                placeholder=self._custom_input_placeholder(question),
            ).model_dump(mode="python"),
        ]
        return ClarificationQuestion.model_validate(data)

    def _custom_input_placeholder(self, question: ClarificationQuestion) -> str:
        if question.id == "q_meal_priority" or question.field == "diet_preferences":
            return "例如：粤菜、川菜、少油少辣、不要海鲜"
        if question.field == "activity_preferences":
            return "例如：livehouse、手作体验、想去海边、不要太吵"
        if question.field == "scene_type":
            return "例如：三位同事、带父母、朋友里有人不爱走路"
        if question.field == "budget_level":
            return "例如：人均 150 以内、总预算 500 左右"
        if question.field == "location":
            return "例如：海珠万达、北京路、离地铁近"
        return "输入你的具体偏好或约束"

    def _scene_question(self) -> ClarificationQuestion:
        return ClarificationQuestion(
            id="q_scene_type",
            field="scene_type",
            question="请选择出行场景",
            reason="同行人会影响活动强度、餐厅类型和路线节奏。",
            options=[
                QuestionOption(value="couple", label="双人约会", description="默认按两人、安静聊天和饭后短距离散步来规划。", patch={"scene_type": "couple", "party_size": 2}, recommended=True),
                QuestionOption(value="family", label="亲子家庭", description="优先考虑孩子体力、室内可控空间和餐厅亲子友好度。", patch={"scene_type": "family", "party_size": 3, "activity_preferences": ["亲子"]}),
                QuestionOption(value="friends", label="朋友聚会", description="按多人同行、拍照聊天和晚餐氛围来平衡路线。", patch={"scene_type": "friends", "party_size": 4}),
                QuestionOption(value="solo", label="单人放松", description="偏向安静、低等待、可独处停留的活动和餐饮。", patch={"scene_type": "solo", "party_size": 1}),
            ],
        )

    def _location_question(self) -> ClarificationQuestion:
        return ClarificationQuestion(
            id="q_location",
            field="location",
            question="请选择出发区域",
            reason="不同区域会影响候选密度和通勤距离。",
            options=[
                QuestionOption(value="天河", label="天河", description="商圈、展馆和餐厅密度高，适合短动线稳妥安排。", patch={"location": "天河"}, recommended=True),
                QuestionOption(value="越秀", label="越秀", description="老城街区、历史建筑和传统餐厅更多，适合城市漫步。", patch={"location": "越秀"}),
                QuestionOption(value="番禺", label="番禺", description="空间更松、亲子和目的地型活动更充足，通勤略长。", patch={"location": "番禺"}),
                QuestionOption(value="海珠", label="海珠", description="滨江、展览和年轻化商圈较集中，适合约会或朋友局。", patch={"location": "海珠"}),
                QuestionOption(value="白云", label="白云", description="自然和大型综合体选择较多，适合轻松半日安排。", patch={"location": "白云"}),
            ],
        )

    def _activity_question(self) -> ClarificationQuestion:
        return ClarificationQuestion(
            id="q_activity_direction",
            field="activity_preferences",
            question="这次更想偏向哪类安排？",
            reason="当前需求比较宽泛，先定体验方向能明显提高推荐贴合度。",
            options=[
                QuestionOption(value="relaxed_food", label="轻松逛吃", description="先保证餐食和商圈可逛，路线不赶，适合没有明确目的地。", patch={"activity_preferences": ["购物"], "requested_meal_slots": ["dinner"]}, recommended=True),
                QuestionOption(value="culture_walk", label="城市散步", description="串联街区、历史感地点和步行体验，适合愿意多走一点。", patch={"activity_preferences": ["citywalk", "历史"], "special_requests": ["步行优先"]}),
                QuestionOption(value="quiet_indoor", label="室内安静", description="优先展览、书店、咖啡等低噪声空间，减少天气和排队影响。", patch={"activity_preferences": ["展览", "咖啡"], "special_requests": ["室内优先"]}),
                QuestionOption(value="parent_child", label="亲子稳妥", description="优先儿童友好、休息点充足、通勤简单的室内活动。", patch={"scene_type": "family", "activity_preferences": ["亲子", "室内"]}),
            ],
        )

    def _weather_question(self) -> ClarificationQuestion:
        return ClarificationQuestion(
            id="q_weather_preference",
            field="special_requests",
            question="当前天气风险较高，要怎么处理？",
            reason="天气风险会影响室内外选择、步行距离和备选方案稳定性。",
            options=[
                QuestionOption(value="indoor", label="室内优先", description="尽量安排商场、展馆、餐厅等室内节点，降低天气风险。", patch={"special_requests": ["室内优先"]}, recommended=True),
                QuestionOption(value="short_walk", label="少走路", description="保留室外可能性，但缩短步行和换乘距离。", patch={"special_requests": ["短距离动线", "少步行"]}),
                QuestionOption(value="flexible", label="都可以", description="允许室内外混合，Agent 只在明显风险时调整路线。", patch={"special_requests": ["室内外都可"]}),
            ],
        )

    def _meal_question(self) -> ClarificationQuestion:
        return ClarificationQuestion(
            id="q_meal_priority",
            field="diet_preferences",
            question="正餐更看重什么？",
            reason="正餐偏好会直接改变餐厅类型、排队风险和预算安排。",
            options=[
                QuestionOption(value="light", label="清淡健康", description="优先低油、清淡或健康餐厅，适合减脂和轻负担晚餐。", patch={"diet_preferences": ["清淡"]}, recommended=True),
                QuestionOption(value="short_queue", label="少排队", description="降低热门排队风险，优先可预约或翻台稳定的餐厅。", patch={"special_requests": ["少排队"]}),
                QuestionOption(value="taste", label="口味优先", description="优先口碑和特色菜，允许预算或等待时间略高一点。", patch={"special_requests": ["口味优先"]}),
            ],
        )

    def _meal_coverage_question(self, constraint: ParsedConstraint) -> ClarificationQuestion:
        slots = self._meal_slots_for_window(constraint.start_time, constraint.duration_hours)
        primary_slot = "lunch" if "lunch" in slots and "dinner" not in slots else "dinner"
        label = "午餐" if primary_slot == "lunch" else "晚餐"
        excluded = slots or ["lunch", "dinner"]
        return ClarificationQuestion(
            id="q_meal_coverage",
            field="requested_meal_slots",
            question=f"这次要把{label}也安排进去吗？",
            reason="当前是半天左右的放松行程，但没有明确是否包含正餐，餐食会明显影响节点数量和路线距离。",
            options=[
                QuestionOption(value="skip_meal", label="不安排正餐", description="只保留活动、咖啡或休息节点，路线更松。", patch={"excluded_meal_slots": excluded}, recommended=True),
                QuestionOption(value="include_meal", label=f"安排{label}", description="会预留正餐时间，并优先选择同商圈或近距离餐厅。", patch={"requested_meal_slots": [primary_slot]}),
                QuestionOption(value="flexible_meal", label="看情况安排", description="若附近有合适餐厅则加入，否则不强行增加远距离节点。", patch={"special_requests": ["餐食可选", "不为吃饭跨远距离"]}),
            ],
        )

    def _budget_question(self) -> ClarificationQuestion:
        return ClarificationQuestion(
            id="q_budget_level",
            field="budget_level",
            question="这次消费预算更接近哪档？",
            reason="候选价格跨度较大，预算选择会明显改变餐厅和活动组合。",
            options=[
                QuestionOption(value="medium", label="中等稳妥", description="优先人均和票价适中的方案，兼顾质量和可控预算。", patch={"budget_level": "medium"}, recommended=True),
                QuestionOption(value="low", label="控制花费", description="优先免费或低人均节点，减少高价餐厅和票务活动。", patch={"budget_level": "low"}),
                QuestionOption(value="high", label="体验优先", description="允许更高人均或票价，优先口碑和特色体验。", patch={"budget_level": "high"}),
            ],
        )

    def _resource_relaxation_question(self, resource_context: dict[str, Any]) -> ClarificationQuestion:
        resource_label = str(resource_context.get("resource_label") or "明确要求的资源")
        return ClarificationQuestion(
            id="q_resource_relaxation",
            field="activity_preferences",
            question="当前资源不足，要怎么放宽？",
            reason=f"{resource_label}暂时没有可用候选，先确认放宽方式能避免生成偏离预期的计划。",
            options=[
                QuestionOption(value="nearby_related", label="找相近体验", description="保留原本氛围，放宽到相似活动或同类商圈娱乐。", patch={"special_requests": ["允许相近体验"]}, recommended=True),
                QuestionOption(value="expand_area", label="扩大区域", description="允许跨到相邻区或更远商圈寻找更匹配资源。", patch={"location": "全城", "special_requests": ["可扩大区域"]}),
                QuestionOption(value="change_theme", label="换个主题", description="不强求原资源，改由 Agent 重新选择更稳妥的体验方向。", patch={"activity_preferences": ["轻松逛吃"], "special_requests": ["主题可调整"]}),
            ],
        )

    def _build_clarification_prompt(
        self,
        constraint: ParsedConstraint,
        form_data: dict[str, Any] | None,
        answered: set[str],
        answered_fields: set[str],
    ) -> str:
        payload = {
            "task": "planning_intent_clarification",
            "rules": [
                "Think like a planning agent before generating an itinerary.",
                "Ask only if you have a real blocker or high-impact ambiguity that would change the plan.",
                "Do not ask about details you can reasonably infer from parsed_constraint, form_data, or profile memory.",
                "Questions must be generated from the actual planning uncertainty, not copied from a template.",
                "Do not ask again about answered_question_ids or answered_patch_fields.",
                "Use short Chinese copy. Include reason when the question changes planning quality.",
                "Mark at most one option per question as recommended=true.",
                "The system will append a custom user-input option after normalization; do not generate duplicate custom-input choices.",
                "If no clarification is needed, return {\"questions\": []}.",
            ],
            "parsed_constraint": constraint.model_dump(mode="json"),
            "form_data": form_data or {},
            "answered_question_ids": sorted(answered),
            "answered_patch_fields": sorted(answered_fields),
            "allowed_patch_fields": [
                "scene_type",
                "party_size",
                "location",
                "max_distance_km",
                "diet_preferences",
                "activity_preferences",
                "budget_level",
                "special_requests",
                "requested_meal_slots",
                "excluded_meal_slots",
            ],
            "option_rules": [
                "Each question needs 2 to 4 fixed options before the system-added custom-input option.",
                "Each option must include value, label, description, patch, and optional recommended.",
                "Patch values must be concrete user intent constraints for allowed_patch_fields.",
            ],
            "response_schema": {
                "questions": [
                    {
                        "id": "stable snake_case id, for example q_activity_direction",
                        "field": "main field affected by this question",
                        "question": "Chinese user-facing question",
                        "reason": "short Chinese reason shown below the question",
                        "options": [{"value": "stable option value", "label": "short label", "description": "clear impact", "patch": {}, "recommended": False}],
                    }
                ]
            },
        }
        return json.dumps(payload, ensure_ascii=False)

    def _normalize_llm_clarification_payload(
        self,
        payload: dict[str, Any],
        answered: set[str],
        answered_fields: set[str],
    ) -> list[ClarificationQuestion]:
        raw_questions = payload.get("questions") if isinstance(payload, dict) else None
        if not isinstance(raw_questions, list):
            return []
        normalized = []
        for raw in raw_questions:
            question = self._normalize_llm_question(raw, answered, answered_fields)
            if question:
                normalized.append(question)
        return normalized

    def _normalize_llm_question(
        self,
        raw: Any,
        answered: set[str],
        answered_fields: set[str],
    ) -> ClarificationQuestion | None:
        if not isinstance(raw, dict):
            return None
        question_id = self._safe_identifier(raw.get("id"))
        field = self._safe_patch_field(raw.get("field"))
        if not question_id or not field or question_id in answered or field in answered_fields:
            return None
        options = self._normalize_llm_options(raw.get("options"))
        question = str(raw.get("question") or "").strip()
        if not question or len(options) < 2:
            return None
        option_patch_fields = {
            patch_field
            for option in options
            for patch_field in option.patch
        }
        if option_patch_fields and option_patch_fields.issubset(answered_fields):
            return None
        reason = str(raw.get("reason") or "").strip()
        return ClarificationQuestion(id=question_id, field=field, question=question[:80], reason=reason[:100], options=options[:4])

    def _normalize_llm_options(self, raw_options: Any) -> list[QuestionOption]:
        if not isinstance(raw_options, list):
            return []
        options = []
        for raw in raw_options:
            if not isinstance(raw, dict):
                continue
            value = self._safe_identifier(raw.get("value"))
            patch = self._sanitize_llm_patch(raw.get("patch"))
            if not value or not patch:
                continue
            options.append(
                QuestionOption(
                    value=value,
                    label=str(raw.get("label") or value).strip()[:24],
                    description=str(raw.get("description") or "").strip()[:120],
                    patch=patch,
                    recommended=bool(raw.get("recommended")),
                )
            )
        recommended_seen = False
        normalized = []
        for option in options:
            if option.recommended and recommended_seen:
                option = option.model_copy(update={"recommended": False})
            recommended_seen = recommended_seen or option.recommended
            normalized.append(option)
        return normalized

    def _sanitize_llm_patch(self, patch: Any) -> dict[str, Any]:
        if not isinstance(patch, dict):
            return {}
        sanitized = {}
        for key, value in patch.items():
            field = self._safe_patch_field(key)
            if field and value not in (None, "", []):
                sanitized[field] = value
        for key in ("diet_preferences", "activity_preferences", "special_requests", "requested_meal_slots", "excluded_meal_slots"):
            if key in sanitized and isinstance(sanitized[key], str):
                sanitized[key] = [sanitized[key]]
            elif key in sanitized and not isinstance(sanitized[key], list):
                sanitized.pop(key, None)
        if "requested_meal_slots" in sanitized:
            sanitized["requested_meal_slots"] = [slot for slot in sanitized["requested_meal_slots"] if slot in {"lunch", "dinner"}]
            if not sanitized["requested_meal_slots"]:
                sanitized.pop("requested_meal_slots", None)
        if "excluded_meal_slots" in sanitized:
            sanitized["excluded_meal_slots"] = [slot for slot in sanitized["excluded_meal_slots"] if slot in {"lunch", "dinner"}]
            if not sanitized["excluded_meal_slots"]:
                sanitized.pop("excluded_meal_slots", None)
        if "scene_type" in sanitized:
            scene_type = self._normalize_scene_type_value(sanitized["scene_type"])
            if scene_type:
                sanitized["scene_type"] = scene_type
            else:
                sanitized.pop("scene_type", None)
        if "budget_level" in sanitized:
            budget_level = self._normalize_budget_level_value(sanitized["budget_level"])
            if budget_level:
                sanitized["budget_level"] = budget_level
            else:
                sanitized.pop("budget_level", None)
        for key in ("party_size", "max_distance_km"):
            if key not in sanitized:
                continue
            try:
                numeric_value = int(sanitized[key])
            except (TypeError, ValueError):
                sanitized.pop(key, None)
                continue
            if numeric_value <= 0:
                sanitized.pop(key, None)
            else:
                sanitized[key] = numeric_value
        if "location" in sanitized:
            location = str(sanitized["location"]).strip()
            if location:
                sanitized["location"] = location
            else:
                sanitized.pop("location", None)
        return sanitized

    def _safe_identifier(self, value: Any) -> str:
        text = str(value or "").strip()
        text = re.sub(r"[^a-zA-Z0-9_\-]", "_", text)
        return text[:48]

    def _safe_patch_field(self, value: Any) -> str:
        field = str(value or "").strip()
        allowed = {
            "scene_type",
            "party_size",
            "location",
            "max_distance_km",
            "diet_preferences",
            "activity_preferences",
            "budget_level",
            "special_requests",
            "requested_meal_slots",
            "excluded_meal_slots",
        }
        return field if field in allowed else ""

    def _answered_question_ids(self, form_data: dict[str, Any] | None) -> set[str]:
        answers = (form_data or {}).get("_clarification_answers")
        if isinstance(answers, dict):
            return {str(key) for key in answers}
        if isinstance(answers, list):
            ids = set()
            for item in answers:
                if isinstance(item, dict) and item.get("question_id"):
                    ids.add(str(item["question_id"]))
            return ids
        return set()

    def _answered_clarification_fields(self, form_data: dict[str, Any] | None) -> set[str]:
        answers = (form_data or {}).get("_clarification_answers")
        fields: set[str] = set()
        answer_items = answers.values() if isinstance(answers, dict) else answers
        if not isinstance(answer_items, list) and not hasattr(answer_items, "__iter__"):
            return fields
        for item in answer_items:
            if not isinstance(item, dict):
                continue
            field = self._safe_patch_field(item.get("field"))
            if field:
                fields.add(field)
            patch = item.get("patch")
            if isinstance(patch, dict):
                for key in patch:
                    patch_field = self._safe_patch_field(key)
                    if patch_field:
                        fields.add(patch_field)
        return fields

    def _has_form_planning_context(self, form_data: dict[str, Any] | None) -> bool:
        form_data = form_data or {}
        fields = {"location", "party_size", "start_time", "duration_hours", "activity_preferences", "budget_level"}
        return any(key in fields and value not in (None, "", []) for key, value in form_data.items())

    def _clarification_round(self, form_data: dict[str, Any] | None) -> int:
        value = (form_data or {}).get("_clarification_round")
        try:
            return max(0, int(value or 0))
        except (TypeError, ValueError):
            return 0

    def _needs_location_clarification(self, constraint: ParsedConstraint) -> bool:
        return False

    def _needs_activity_clarification(self, constraint: ParsedConstraint) -> bool:
        raw_text = str(constraint.raw_text or "").strip()
        if not raw_text or not self._is_semantically_broad_request(raw_text):
            return False
        if self._contains_activity_signal(raw_text):
            return False
        source = constraint.field_sources.get("activity_preferences")
        return source not in {"raw_text", "form"}

    def _needs_scene_clarification(self, constraint: ParsedConstraint, form_data: dict[str, Any] | None) -> bool:
        if constraint.scene_type or self._has_form_planning_context(form_data):
            return False
        return self._is_semantically_broad_request(str(constraint.raw_text or ""))

    def _needs_weather_clarification(self, constraint: ParsedConstraint) -> bool:
        risk = str((constraint.weather_context or {}).get("risk_level") or "").lower()
        if risk != "high":
            return False
        text = " ".join([str(constraint.raw_text or ""), *constraint.special_requests])
        return not any(token in text for token in ("室内", "室外", "户外", "少步行", "少走路", "短距离", "不怕雨", "不怕晒"))

    def _needs_meal_clarification(self, constraint: ParsedConstraint) -> bool:
        if not self._is_semantically_broad_request(str(constraint.raw_text or "")):
            return False
        if not constraint.requested_meal_slots:
            return False
        if constraint.diet_preferences and constraint.field_sources.get("diet_preferences") in {"raw_text", "form"}:
            return False
        text = " ".join([*constraint.diet_preferences, *constraint.special_requests])
        if any(alias in text for _, aliases in FOOD_PREFERENCE_ALIASES for alias in aliases):
            return False
        return not any(token in text for token in ("清淡", "低脂", "减脂", "少排队", "口味", "重口味", "孩子爱吃"))

    def _needs_meal_coverage_clarification(self, constraint: ParsedConstraint) -> bool:
        if constraint.requested_meal_slots or constraint.excluded_meal_slots:
            return False
        text = " ".join([str(constraint.raw_text or ""), *constraint.activity_preferences, *constraint.special_requests])
        compact = re.sub(r"\s+", "", text.lower())
        if any(token in compact for token in ("吃饭", "正餐", "午餐", "晚餐", "餐厅", "不吃饭", "不用吃饭", "不安排吃饭", "不需要吃饭", "nomeal", "skipmeal")):
            return False
        half_day = any(token in compact for token in ("半天", "半日", "halfday", "half-day"))
        relaxed = any(token in compact for token in ("放松", "轻松", "阅读", "咖啡", "安静", "独处"))
        has_meal_window = bool(self._meal_slots_for_window(constraint.start_time, constraint.duration_hours))
        return half_day and relaxed and has_meal_window

    def _needs_budget_clarification(self, constraint: ParsedConstraint, resource_context: dict[str, Any] | None) -> bool:
        source = constraint.field_sources.get("budget_level")
        if source in {"raw_text", "form"}:
            return False
        if not self._is_semantically_broad_request(str(constraint.raw_text or "")):
            return False
        return bool((resource_context or {}).get("budget_divergent"))

    def _needs_resource_relaxation(self, resource_context: dict[str, Any] | None) -> bool:
        return bool((resource_context or {}).get("resource_gap"))

    def _is_short_ambiguous_request(self, raw_text: str) -> bool:
        text = re.sub(r"\s+", "", raw_text)
        return 0 < len(text) <= 8 and any(token in text for token in ("随便", "安排", "出去", "出门", "周末", "玩", "逛逛"))

    def _is_semantically_broad_request(self, raw_text: str) -> bool:
        text = re.sub(r"\s+", "", str(raw_text or "").lower())
        if not text:
            return False
        broad_tokens = (
            "随便", "都行", "你看着办", "看着办", "安排一下", "帮我安排", "周末出去玩",
            "周末出门", "出去玩", "出门玩", "轻松点", "轻松一点", "有意思", "别太累",
            "不太累", "怎么过", "玩一下", "安排个", "安排一个",
            "whatever", "anything", "up to you",
        )
        if any(token in text for token in broad_tokens):
            return True
        return self._is_short_ambiguous_request(raw_text)

    def _contains_activity_signal(self, raw_text: str) -> bool:
        text = raw_text.lower()
        tokens = (
            "桌游", "互动", "密室", "剧本", "游戏", "citywalk", "历史", "城市感", "散步", "逛街", "购物",
            "商场", "步行街", "看展", "展览", "咖啡", "书店", "公园", "野餐", "亲子", "乐园", "博物馆",
            "拍照", "约会", "shopping", "mall", "walk", "coffee",
        )
        return any(token in text for token in tokens)

    def _parse_with_llm(self, raw_text: str, form_data: dict[str, Any], profile: dict) -> dict:
        prompt = (
            "Extract planning constraints from the user's CURRENT request.\n"
            "CRITICAL RULES:\n"
            "1. raw_text is the PRIMARY signal — it reflects what the user wants RIGHT NOW.\n"
            "2. form_data is user-selected UI input — treat as confirmed intent.\n"
            "3. user_profile is HISTORICAL context only — use it ONLY to fill gaps when raw_text "
            "and form_data provide no signal. Never let profile override an explicit intent in raw_text.\n"
            "4. Example: if profile says cuisine=['粤菜'] but raw_text says '想吃川菜', extract cuisine from raw_text.\n"
            "5. Example: if profile shows scene_bias='family' but raw_text says '和朋友出去玩', extract scene_type='friends'.\n"
            "6. user_profile.behavior_profile is a Behavior Account Index (BAI), not a personality test. "
            "Use it only as historical context for preferences and friction tolerance; never override current intent.\n"
            "Return JSON with keys: "
            "scene_type(family/friends/solo/couple/null), party_size, members, start_time, "
            "duration_hours, location, max_distance_km, diet_preferences, "
            "activity_preferences, budget_level(low/medium/high/null), special_requests, "
            "requested_meal_slots, excluded_meal_slots.\n"
            "Do not include scene_analysis unless the user explicitly provides analytical notes.\n"
            f"user_profile (historical, lowest priority): {profile}\n"
            f"form_data (user-selected, high priority): {form_data}\n"
            f"raw_text (current intent, highest priority): {raw_text}"
        )
        return self.llm_client.parse_json(prompt, SYSTEM_PROMPT)

    def _apply_defaults(self, parsed: dict, profile: dict) -> dict:
        preferences = profile.get("preferences", {})
        parsed = dict(parsed or {})
        field_sources = parsed.setdefault("field_sources", {})
        if not parsed.get("party_size"):
            parsed["party_size"] = max(len(parsed.get("members") or []), 1)
            field_sources.setdefault("party_size", "default")
        if not parsed.get("start_time"):
            parsed["start_time"] = self.agent_config.default_start_time
            field_sources.setdefault("start_time", "default")
        if not parsed.get("duration_hours"):
            parsed["duration_hours"] = self.agent_config.default_duration_hours
            field_sources.setdefault("duration_hours", "default")
        if not parsed.get("max_distance_km"):
            parsed["max_distance_km"] = preferences.get("max_distance_km", self.agent_config.default_max_distance_km)
            field_sources.setdefault("max_distance_km", "profile" if preferences.get("max_distance_km") else "default")
        if not parsed.get("budget_level"):
            parsed["budget_level"] = preferences.get("budget_level", "medium")
            field_sources.setdefault("budget_level", "profile" if preferences.get("budget_level") else "default")
        if not parsed.get("diet_preferences"):
            parsed["diet_preferences"] = preferences.get("dietary", [])
            field_sources.setdefault("diet_preferences", "profile" if preferences.get("dietary") else "default")
        if not parsed.get("members"):
            parsed["members"] = [{"role": "self"}]
            field_sources.setdefault("members", "default")
        if profile.get("behavior_profile"):
            parsed["behavior_profile"] = profile.get("behavior_profile")

        # activity_preferences from profile are only used when the prompt did not specify
        # a conflicting scene_type. Profile activity preferences (e.g. "亲子") should not
        # leak into a "friends" or "solo" outing.
        profile_activities = preferences.get("activity", [])
        scene_type = parsed.get("scene_type")
        profile_scene = preferences.get("scene_bias", "")
        current_activity_source = field_sources.get("activity_preferences")
        if current_activity_source not in {"raw_text", "form"} and profile_activities:
            if not scene_type or not profile_scene or scene_type == profile_scene:
                parsed["activity_preferences"] = profile_activities
                field_sources["activity_preferences"] = "profile"
        if not parsed.get("activity_preferences"):
            if scene_type and profile_scene and scene_type != profile_scene:
                parsed["activity_preferences"] = []
                field_sources.setdefault("activity_preferences", "default")
            else:
                parsed["activity_preferences"] = profile_activities
                field_sources.setdefault("activity_preferences", "profile" if profile_activities else "default")

        return parsed

    def _merge_form_data(self, parsed: dict, form_data: dict[str, Any]) -> dict:
        explicit_fields = form_data.get("_explicit_fields") if isinstance(form_data, dict) else None
        explicit_set = {str(field) for field in explicit_fields} if isinstance(explicit_fields, list) else None
        for key, value in form_data.items():
            if str(key).startswith("_"):
                continue
            if explicit_set is not None and key not in explicit_set and key in {
                "location",
                "party_size",
                "start_time",
                "duration_hours",
                "max_distance_km",
                "budget_level",
                "diet_preferences",
                "activity_preferences",
            }:
                continue
            if value not in (None, "", []):
                if parsed.get("field_sources", {}).get(key) == "raw_text":
                    continue
                parsed[key] = value
                parsed.setdefault("field_sources", {})[key] = "form"
        return parsed

    def _normalize_schema_values(self, parsed: dict) -> dict:
        if not isinstance(parsed.get("field_sources"), dict):
            parsed["field_sources"] = {}
        for key in ("diet_preferences", "activity_preferences", "special_requests", "requested_meal_slots", "excluded_meal_slots"):
            if parsed.get(key) is None:
                parsed[key] = []
            elif isinstance(parsed.get(key), str):
                parsed[key] = [parsed[key]]
            elif not isinstance(parsed.get(key), list):
                parsed[key] = []
        parsed["requested_meal_slots"] = [slot for slot in parsed["requested_meal_slots"] if slot in {"lunch", "dinner"}]
        parsed["excluded_meal_slots"] = [slot for slot in parsed["excluded_meal_slots"] if slot in {"lunch", "dinner"}]
        parsed["scene_analysis"] = self._normalize_scene_analysis(parsed.get("scene_analysis"))

        scene_type = parsed.get("scene_type")
        normalized_scene_type = self._normalize_scene_type_value(scene_type)
        if scene_type not in (None, "") and normalized_scene_type is None:
            parsed.get("field_sources", {}).pop("scene_type", None)
        parsed["scene_type"] = normalized_scene_type
        self._align_scene_with_party_size(parsed)

        budget = parsed.get("budget_level")
        normalized_budget = self._normalize_budget_level_value(budget)
        if budget not in (None, "") and normalized_budget is None:
            parsed.get("field_sources", {}).pop("budget_level", None)
        parsed["budget_level"] = normalized_budget

        anchor = parsed.get("destination_anchor")
        if anchor is not None:
            anchor_text = str(anchor).strip()
            if self._is_valid_destination_anchor(anchor_text):
                parsed["destination_anchor"] = anchor_text
            else:
                parsed["destination_anchor"] = None
                parsed.get("field_sources", {}).pop("destination_anchor", None)

        role_map = {
            "me": "self",
            "myself": "self",
            "我": "self",
            "自己": "self",
            "wife": "spouse",
            "husband": "spouse",
            "spouse": "spouse",
            "妻子": "spouse",
            "老婆": "spouse",
            "丈夫": "spouse",
            "kid": "child",
            "kids": "child",
            "child": "child",
            "孩子": "child",
            "小孩": "child",
            "friend": "friend",
            "friends": "friend",
            "朋友": "friend",
            "parent": "parent",
            "父母": "parent",
        }
        members = parsed.get("members") or []
        normalized_members = []
        for member in members:
            if not isinstance(member, dict):
                continue
            role = member.get("role") or member.get("type")
            if isinstance(role, str):
                member = {**member, "role": role_map.get(role.strip().lower(), role)}
            if "role" not in member:
                member["role"] = "self"
            count = member.get("count")
            if isinstance(count, int) and count > 1:
                for index in range(count):
                    if member["role"] == "adult":
                        role = "self" if index == 0 else "spouse"
                    else:
                        role = member["role"]
                    normalized_members.append({key: value for key, value in {**member, "role": role}.items() if key != "count"})
            else:
                if member["role"] == "adult":
                    member["role"] = "self"
                normalized_members.append({key: value for key, value in member.items() if key != "count"})
        parsed["members"] = normalized_members or [{"role": "self"}]
        return parsed

    def _align_scene_with_party_size(self, parsed: dict) -> None:
        try:
            party_size = int(parsed.get("party_size") or 0)
        except (TypeError, ValueError):
            party_size = 0
        if party_size != 1:
            return
        if self._has_explicit_scene_signal(str(parsed.get("raw_text") or "")):
            return
        if parsed.get("scene_type") == "family":
            parsed["scene_type"] = "solo"
            parsed["members"] = [{"role": "self"}]
            parsed.setdefault("field_sources", {})["scene_type"] = "form"
            parsed.setdefault("field_sources", {})["members"] = "form"

    def _has_explicit_scene_signal(self, raw_text: str) -> bool:
        text = str(raw_text or "").lower()
        signals = (
            "family",
            "parent",
            "kid",
            "child",
            "亲子",
            "孩子",
            "家人",
            "friend",
            "friends",
            "colleague",
            "朋友",
            "同事",
            "聚会",
            "couple",
            "date",
            "dating",
            "约会",
            "情侣",
            "两人",
            "两个人",
            "solo",
            "alone",
            "一个人",
            "独自",
        )
        return any(token in text for token in signals)

    def _normalize_scene_type_value(self, value: Any) -> str | None:
        if value is None:
            return None
        text = str(value or "").strip().lower()
        scene_map = {
            "family": "family",
            "family_outing": "family",
            "family_trip": "family",
            "parent_child": "family",
            "kids": "family",
            "亲子": "family",
            "家庭": "family",
            "friends": "friends",
            "friend_outing": "friends",
            "friends_outing": "friends",
            "group": "friends",
            "朋友": "friends",
            "聚会": "friends",
            "solo": "solo",
            "solo_outing": "solo",
            "alone": "solo",
            "一个人": "solo",
            "独处": "solo",
            "couple": "couple",
            "date": "couple",
            "dating": "couple",
            "couple_outing": "couple",
            "romantic": "couple",
            "partner": "couple",
            "spouse_date": "couple",
            "约会": "couple",
            "情侣": "couple",
            "夫妻": "couple",
        }
        return scene_map.get(text)

    def _normalize_budget_level_value(self, value: Any) -> str | None:
        if value is None:
            return None
        text = str(value or "").strip().lower()
        budget_map = {
            "low": "low",
            "cheap": "low",
            "budget": "low",
            "省钱": "low",
            "控制花费": "low",
            "medium": "medium",
            "mid": "medium",
            "moderate": "medium",
            "normal": "medium",
            "中等": "medium",
            "high": "high",
            "expensive": "high",
            "premium": "high",
            "体验优先": "high",
        }
        return budget_map.get(text)

    def _normalize_scene_analysis(self, value: Any) -> list[dict]:
        defaults = [item.model_dump() for item in default_scene_analysis()]
        by_dimension = {item["dimension"]: item for item in defaults}
        if isinstance(value, list):
            for item in value:
                if not isinstance(item, dict):
                    continue
                dimension = str(item.get("dimension") or "").strip()
                if not dimension:
                    continue
                label = str(item.get("label") or by_dimension.get(dimension, {}).get("label") or dimension)
                signal = str(item.get("signal") or item.get("finding") or "")
                try:
                    priority = int(item.get("priority", by_dimension.get(dimension, {}).get("priority", 50)))
                except (TypeError, ValueError):
                    priority = 50
                by_dimension[dimension] = {
                    "dimension": dimension,
                    "label": label,
                    "signal": signal,
                    "priority": max(0, min(100, priority)),
                }
        ordered = []
        seen = set()
        for dimension, _ in SCENE_ANALYSIS_DIRECTIONS:
            ordered.append(by_dimension[dimension])
            seen.add(dimension)
        extras = [item for key, item in by_dimension.items() if key not in seen]
        return ordered + extras
