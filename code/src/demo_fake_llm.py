import json


class DemoFakeLLMClient:
    def parse_json(self, prompt: str, system: str = "") -> dict:
        if "planning_intent_clarification" in prompt:
            return self._clarification_result(prompt)
        if "Extract planning constraints" in prompt:
            return self._parse_constraints(prompt)
        if "Evaluate current plan risk" in prompt:
            return self._risk_result()
        if "Generate one ordered main itinerary chain" in prompt or "main_steps" in prompt:
            return self._main_chain_seed_result(prompt)
        if "child_nodes" in prompt and "Generate exactly 3 lightweight child plan nodes" in prompt:
            return self._child_nodes_result(prompt)
        return self._plan_result(prompt)

    def _clarification_result(self, prompt: str) -> dict:
        try:
            payload = json.loads(prompt)
        except Exception:
            return {"questions": []}
        raw_text = str((payload.get("parsed_constraint") or {}).get("raw_text") or "")
        answered = set(payload.get("answered_question_ids") or [])
        if "随便安排" not in raw_text or "q_activity_direction" in answered:
            return {"questions": []}
        return {
            "questions": [
                {
                    "id": "q_activity_direction",
                    "field": "activity_preferences",
                    "question": "你希望这次先明确哪种体验方向？",
                    "options": [
                        {
                            "value": "quiet_indoor",
                            "label": "室内安静",
                            "description": "少晒少走路，以展览、咖啡和可坐下休息的空间为主。",
                            "patch": {"activity_preferences": ["展览", "咖啡"], "special_requests": ["室内优先"]},
                        },
                        {
                            "value": "relaxed_food",
                            "label": "轻松逛吃",
                            "description": "先保证餐食和商圈可逛，路线不赶。",
                            "patch": {"activity_preferences": ["购物"], "requested_meal_slots": ["dinner"]},
                        },
                    ],
                }
            ]
        }

    def _parse_constraints(self, prompt: str) -> dict:
        current_request = prompt.split("raw_text (current intent, highest priority):", 1)[-1]
        if any(keyword in current_request for keyword in ["朋友", "同事", "闺蜜", "聚会"]):
            return {
                "scene_type": "friends",
                "party_size": 4,
                "members": [{"role": "self"}, {"role": "friend"}, {"role": "friend"}, {"role": "friend"}],
                "start_time": "15:00",
                "duration_hours": 5,
                "location": "越秀区",
                "max_distance_km": 10,
                "diet_preferences": [],
                "activity_preferences": ["拍照", "citywalk", "艺术"],
                "budget_level": "medium",
                "special_requests": [],
            }
        if any(keyword in current_request for keyword in ["自己", "一个人", "独处"]):
            return {
                "scene_type": "solo",
                "party_size": 1,
                "members": [{"role": "self"}],
                "start_time": "14:00",
                "duration_hours": 4,
                "location": "越秀区北京路",
                "max_distance_km": 6,
                "diet_preferences": ["低脂"],
                "activity_preferences": ["阅读", "咖啡", "安静"],
                "budget_level": "low",
                "special_requests": [],
            }
        if any(keyword in current_request.lower() for keyword in ["约会", "情侣", "夫妻", "两个人", "对象", "couple", "date", "dating"]):
            return {
                "scene_type": "couple",
                "party_size": 2,
                "members": [{"role": "self"}, {"role": "spouse"}],
                "start_time": "15:00",
                "duration_hours": 5,
                "location": "天河区珠江新城",
                "max_distance_km": 15,
                "diet_preferences": ["低脂"],
                "activity_preferences": ["艺术", "拍照", "夜景"],
                "budget_level": "high",
                "special_requests": ["安静", "适合聊天"],
            }
        return {
            "scene_type": "family",
            "party_size": 3,
            "members": [{"role": "self"}, {"role": "spouse", "diet": "减脂"}, {"role": "child", "age": 5}],
            "start_time": "14:00",
            "duration_hours": 5,
            "location": "天河区珠江新城",
            "max_distance_km": 8,
            "diet_preferences": ["减脂"],
            "activity_preferences": ["亲子", "室内"],
            "budget_level": "medium",
            "special_requests": [],
        }

    def _risk_result(self) -> dict:
        return {
            "plan_id": "p_test",
            "status": "needs_attention",
            "last_evaluated_at": "2026-04-29T00:00:00+00:00",
            "timeline": [
                {"step_id": "s_101", "risk_level": "none", "risk_detail": "", "suggested_alternative": None},
                {
                    "step_id": "s_104",
                    "risk_level": "medium",
                    "risk_detail": "Demo 可用性显示餐厅排队风险升高。",
                    "suggested_alternative": {
                        "restaurant_id": "r_003",
                        "title": "陶陶居·臻品店(天河城店)",
                        "reason": "模拟数据中排队更短。",
                    },
                },
            ],
            "suggested_alternatives": [{"restaurant_id": "r_003", "title": "陶陶居·臻品店(天河城店)"}],
        }

    def _plan_result(self, prompt: str) -> dict:
        scene_type = self._extract_scene_type(prompt)
        if scene_type == "friends":
            return {"candidates": [self._friends_plan()]}
        if scene_type == "solo":
            return {"candidates": [self._solo_plan()]}
        if scene_type == "couple":
            return {"candidates": [self._couple_plan()]}
        return {"candidates": [self._family_plan()]}

    def _main_chain_seed_result(self, prompt: str) -> dict:
        scene_type = self._extract_scene_type(prompt)
        if scene_type == "couple":
            return {
                "main_steps": [
                    {
                        "title": "炳胜品味晚餐",
                        "summary": "安静高预算粤菜晚餐，适合两人聊天。",
                        "direction_hint": "晚餐优先",
                        "differentiation": "先满足吃饭和氛围需求",
                        "step": {
                            "time": "18:00-19:20",
                            "type": "meal",
                            "title": "炳胜品味晚餐",
                            "detail": "选择珠江新城旗舰店，高预算、环境稳定，适合约会开场。",
                            "restaurant_id": "r_002",
                            "meal_slot": "dinner",
                            "is_main_meal": True,
                            "estimated_cost": 520,
                        },
                    },
                    {
                        "title": "天河城饭后轻逛",
                        "summary": "饭后转入室内商场短距离逛街。",
                        "direction_hint": "饭后逛街",
                        "differentiation": "贴合吃完饭以后逛街",
                        "step": {
                            "time": "19:30-20:35",
                            "type": "activity",
                            "title": "天河城饭后轻逛",
                            "detail": "从餐厅短途前往天河城，避开雨天露天长距离步行。",
                            "poi_id": "a_003",
                            "estimated_cost": 0,
                        },
                    },
                ]
            }
        if scene_type == "friends":
            return {"main_steps": [self._step_payload("北京路步行街", "activity"), self._step_payload("陶陶居酒家(北京路店)", "restaurant")]}
        if scene_type == "solo":
            return {"main_steps": [self._step_payload("安静书店", "activity"), self._step_payload("咖啡休息", "activity")]}
        return {
            "main_steps": [
                self._step_payload("广东省博物馆", "activity", poi_id="a_001"),
                self._step_payload("正佳广场轻松逛", "activity", poi_id="a_003"),
                self._step_payload("广州酒家·粤宴花城", "meal", restaurant_id="r_001", meal_slot="dinner", is_main_meal=True),
            ]
        }

    def _step_payload(self, title: str, step_type: str, poi_id: str | None = None, restaurant_id: str | None = None, meal_slot: str | None = None, is_main_meal: bool = False) -> dict:
        return {
            "title": title,
            "summary": f"{title}，距离短、节奏稳。",
            "direction_hint": "主链节点",
            "differentiation": "匹配当前需求",
            "step": {
                "time": "",
                "type": step_type,
                "title": title,
                "detail": f"{title}适合当前约束。",
                "poi_id": poi_id,
                "restaurant_id": restaurant_id,
                "meal_slot": meal_slot,
                "is_main_meal": is_main_meal,
                "estimated_cost": 0,
            },
        }

    def _child_nodes_result(self, prompt: str) -> dict:
        scene_type = self._extract_scene_type(prompt)
        base_titles = {
            "friends": ["艺术展轻逛", "街区咖啡聊天", "小馆聚餐"],
            "solo": ["安静书店", "低强度散步", "咖啡休息"],
            "couple": ["花园散步", "夜景餐厅", "安静咖啡"],
            "family": ["室内亲子乐园", "儿童书店轻逛", "清淡晚餐"],
        }.get(scene_type, ["轻松活动", "附近补充", "晚餐安排"])
        return {
            "child_nodes": [
                {
                    "title": title,
                    "summary": f"{title}，距离短、节奏稳。",
                    "direction_hint": ["稳妥近距离", "探索补充", "平衡收尾"][index],
                    "differentiation": ["少排队优先", "体验丰富", "餐饮匹配"][index],
                    "transport_from_parent": {
                        "recommended_mode": ["taxi", "walk", "metro"][index],
                        "options": [
                            {
                                "mode": "taxi",
                                "duration_minutes": [15, 10, 18][index],
                                "distance_km": [3.2, 0.8, 5.0][index],
                                "estimated_cost": [25, 15, 32][index],
                                "route_summary": "模拟打车路线。",
                                "traffic_level": "medium",
                                "is_recommended": index == 0,
                                "reason": "耗时更短。",
                            },
                            {
                                "mode": "walk",
                                "duration_minutes": [42, 8, 66][index],
                                "distance_km": [3.2, 0.8, 5.0][index],
                                "estimated_cost": 0,
                                "route_summary": "模拟步行路线。",
                                "traffic_level": "low",
                                "is_recommended": index == 1,
                                "reason": "零成本。",
                            },
                        ],
                    },
                    "step": {
                        "time": "",
                        "type": "restaurant" if index == 2 else "activity",
                        "title": title,
                        "detail": f"{title}适合当前约束。",
                        "estimated_cost": [180, 80, 260][index],
                    },
                }
                for index, title in enumerate(base_titles)
            ]
        }

    def _extract_scene_type(self, prompt: str) -> str:
        try:
            payload = json.loads(prompt)
            constraint = next(
                (value for key, value in payload.items() if isinstance(key, str) and key.startswith("primary_constraint")),
                payload.get("constraint") or {},
            )
            return constraint.get("scene_type") or "family"
        except Exception:
            if '"scene_type": "friends"' in prompt:
                return "friends"
            if '"scene_type": "solo"' in prompt:
                return "solo"
            if '"scene_type": "couple"' in prompt:
                return "couple"
            return "family"

    def _merchant_evaluation(self, **overrides) -> dict:
        result = {
            "taste_quality": 86,
            "price_value": 78,
            "distance_convenience": 82,
            "queue_reservation": 65,
            "service_stability": 80,
            "environment_fit": 88,
            "dietary_match": 92,
            "party_fit": 90,
        }
        result.update(overrides)
        return result

    def _family_plan(self) -> dict:
        return {
            "candidate_id": "c_001",
            "title": "AI 广东省博物馆 + 广州酒家家庭晚餐",
            "score": 92,
            "score_breakdown": {
                "crowd_fit": 28,
                "executability": 27,
                "distance_transport": 18,
                "time_flow": 9,
                "surprise": 10,
            },
            "summary": "使用 demo_mock 候选资源生成可执行家庭行程。",
            "timeline": [
                self._transport_step("s_101", "14:00-14:25", "打车出发", "从家打车前往广东省博物馆。"),
                {
                    "step_id": "s_102",
                    "time": "14:30-16:30",
                    "type": "activity",
                    "title": "广东省博物馆",
                    "poi_id": "a_001",
                    "detail": "适合 5 岁儿童的室内岭南文化活动。",
                    "estimated_cost": 0,
                    "status": "pending",
                    "evidence": "来自 demo_mock POI 数据库。",
                    "risks": [],
                    "alternatives": [{"poi_id": "a_003", "title": "正佳广场", "reason": "雨天室内亲子备选"}],
                },
                {
                    "step_id": "s_104",
                    "time": "17:30-18:40",
                    "type": "meal",
                    "title": "广州酒家·粤宴花城",
                    "restaurant_id": "r_001",
                    "detail": "适合家庭晚餐的广州经典粤菜餐厅。",
                    "estimated_cost": 480,
                    "status": "pending",
                    "evidence": "来自 demo_mock 餐厅数据库。",
                    "merchant_evaluation": self._merchant_evaluation(),
                    "risks": [{"type": "queue", "level": "medium", "detail": "预计排队 25 分钟。"}],
                    "alternatives": [{"restaurant_id": "r_003", "title": "陶陶居·臻品店(天河城店)", "reason": "同区老字号点心备选"}],
                },
                self._transport_step("s_105", "18:40-19:00", "打车回家", "晚餐后打车回家。"),
            ],
            "actions": [
                {"type": "book_ride", "target": "s_101", "step_id": "s_101", "time": "14:00", "from_location": "home", "to": "广东省博物馆"},
                {"type": "book_activity_ticket", "target": "a_001", "step_id": "s_102", "time": "14:30"},
                {"type": "reserve_restaurant", "target": "r_001", "step_id": "s_104", "time": "17:30"},
                {"type": "book_ride", "target": "s_105", "step_id": "s_105", "time": "18:40", "from_location": "广州酒家·粤宴花城", "to": "home"},
            ],
            "share_message": "下午去广东省博物馆，晚餐安排广州酒家，已预留交通时间。",
        }

    def _couple_plan(self) -> dict:
        return {
            "candidate_id": "c_001",
            "title": "AI 炳胜品味晚餐 + 天河城饭后轻逛",
            "score": 93,
            "score_breakdown": {
                "crowd_fit": 29,
                "executability": 27,
                "distance_transport": 18,
                "time_flow": 10,
                "surprise": 9,
            },
            "summary": "安静约会行程，先晚餐再逛街。",
            "timeline": [
                {
                    "step_id": "s_102",
                    "time": "18:00-19:20",
                    "type": "meal",
                    "title": "炳胜品味晚餐",
                    "restaurant_id": "r_002",
                    "detail": "高预算粤菜晚餐，环境稳定适合聊天。",
                    "estimated_cost": 520,
                    "merchant_evaluation": self._merchant_evaluation(environment_fit=94, party_fit=96),
                    "risks": [],
                    "alternatives": [{"restaurant_id": "r_003", "title": "陶陶居·臻品店(天河城店)", "reason": "同商圈备选"}],
                },
                {
                    "step_id": "s_103",
                    "time": "19:30-20:35",
                    "type": "activity",
                    "title": "天河城饭后轻逛",
                    "poi_id": "a_003",
                    "detail": "饭后短距离逛街，不安排长距离露天步行。",
                    "estimated_cost": 0,
                    "risks": [],
                    "alternatives": [],
                },
            ],
            "actions": [],
            "share_message": "18:00 先吃安静晚餐，饭后在天河商圈轻松逛街。",
        }


    def _friends_plan(self) -> dict:
        return {
            "candidate_id": "c_001",
            "title": "AI 北京路 Citywalk + 老字号聚会晚餐",
            "score": 90,
            "score_breakdown": {
                "crowd_fit": 26,
                "executability": 26,
                "distance_transport": 17,
                "time_flow": 11,
                "surprise": 10,
            },
            "summary": "朋友聚会行程，聚焦艺术与美食。",
            "timeline": [
                self._transport_step("s_101", "15:00-15:20", "打车前往北京路", "从家打车前往北京路步行街。"),
                {
                    "step_id": "s_102",
                    "time": "15:30-17:30",
                    "type": "activity",
                    "title": "北京路步行街",
                    "poi_id": "a_006",
                    "detail": "探索广州老城商业街，适合朋友拍照打卡。",
                    "estimated_cost": 0,
                    "status": "pending",
                    "evidence": "来自 demo_mock POI 数据库。",
                    "risks": [],
                    "alternatives": [{"poi_id": "a_007", "title": "越秀公园", "reason": "老城户外替代选择"}],
                },
                {
                    "step_id": "s_103",
                    "time": "18:00-19:30",
                    "type": "meal",
                    "title": "陶陶居酒家(北京路店)",
                    "restaurant_id": "r_004",
                    "detail": "朋友聚会广式点心老字号，老城氛围好。",
                    "estimated_cost": 480,
                    "status": "pending",
                    "evidence": "来自 demo_mock 餐厅数据库。",
                    "merchant_evaluation": self._merchant_evaluation(dietary_match=70, party_fit=94),
                    "risks": [{"type": "weather", "level": "low", "detail": "雨天露台可能关闭。"}],
                    "alternatives": [{"restaurant_id": "r_006", "title": "太平馆(北京路店)", "reason": "怀旧广式西餐备选"}],
                },
                self._transport_step("s_104", "19:30-19:50", "打车回家", "晚餐后打车回家。"),
            ],
            "actions": [
                {"type": "book_ride", "target": "s_101", "step_id": "s_101", "time": "15:00", "from_location": "home", "to": "北京路步行街"},
                {"type": "reserve_restaurant", "target": "r_004", "step_id": "s_103", "time": "18:00"},
                {"type": "book_ride", "target": "s_104", "step_id": "s_104", "time": "19:30", "from_location": "陶陶居酒家(北京路店)", "to": "home"},
            ],
            "share_message": "下午逛北京路，晚上去陶陶居聚餐。",
        }

    def _solo_plan(self) -> dict:
        return {
            "candidate_id": "c_001",
            "title": "AI 陈家祠 + 老城安静晚餐",
            "score": 88,
            "score_breakdown": {
                "crowd_fit": 29,
                "executability": 28,
                "distance_transport": 15,
                "time_flow": 10,
                "surprise": 6,
            },
            "summary": "单人周末安静独处行程。",
            "timeline": [
                self._transport_step("s_101", "14:00-14:15", "地铁前往陈家祠", "搭乘地铁前往陈家祠。"),
                {
                    "step_id": "s_102",
                    "time": "14:30-16:30",
                    "type": "activity",
                    "title": "陈家祠",
                    "poi_id": "a_008",
                    "detail": "安静看岭南建筑与非遗展陈，享受独处时光。",
                    "estimated_cost": 10,
                    "status": "pending",
                    "evidence": "来自 demo_mock POI 数据库。",
                    "risks": [],
                    "alternatives": [{"poi_id": "a_009", "title": "南越王博物院", "reason": "同样适合安静独处"}],
                },
                {
                    "step_id": "s_104",
                    "time": "18:00-18:50",
                    "type": "meal",
                    "title": "太平馆(北京路店)",
                    "restaurant_id": "r_006",
                    "detail": "安静怀旧广式西餐。",
                    "estimated_cost": 110,
                    "status": "pending",
                    "evidence": "来自 demo_mock 餐厅数据库。",
                    "merchant_evaluation": self._merchant_evaluation(price_value=85, party_fit=78),
                    "risks": [],
                    "alternatives": [],
                },
            ],
            "actions": [{"type": "reserve_restaurant", "target": "r_006", "step_id": "s_104", "time": "18:00"}],
            "share_message": "陈家祠看展 + 老城安静晚餐。",
        }

    def _transport_step(self, step_id: str, time: str, title: str, detail: str) -> dict:
        return {
            "step_id": step_id,
            "time": time,
            "type": "transport",
            "title": title,
            "detail": detail,
            "estimated_cost": 28,
            "status": "pending",
            "evidence": "Demo 打车服务可执行。",
            "risks": [],
            "alternatives": [],
        }
