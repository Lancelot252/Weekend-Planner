from __future__ import annotations

from ...models import PlanTree
from .plan_quality_validator import PlanQualityValidator


class PlanValidator:
    def __init__(self):
        self.quality_validator = PlanQualityValidator()

    def validate_tree(self, tree: PlanTree) -> list[str]:
        errors: list[str] = []
        seen_resources: set[str] = set()
        meal_slots: set[str] = set()
        for node_id in tree.main_node_ids:
            node = tree.nodes.get(node_id)
            if not node:
                errors.append(f"missing main node: {node_id}")
                continue
            if tree.status == "ready":
                if not node.step:
                    errors.append(f"ready main node missing step: {node_id}")
                elif self._requires_resource_id(node.step.type) and not self._resource_id(node):
                    errors.append(f"ready main node missing executable resource id: {node_id}")
                if not node.transport_from_parent:
                    errors.append(f"ready main node missing route: {node_id}")
            if node.step and node.step.type == "meal" and node.step.meal_slot:
                if node.step.meal_slot in meal_slots:
                    errors.append(f"duplicate meal slot: {node.step.meal_slot}")
                meal_slots.add(node.step.meal_slot)
            resource_id = self._resource_id(node)
            if resource_id:
                if resource_id in seen_resources:
                    errors.append(f"duplicate resource id: {resource_id}")
                seen_resources.add(resource_id)
            if len(node.children_ids) > 3:
                errors.append(f"too many alternatives for {node_id}")
            for child_id in node.children_ids:
                child = tree.nodes.get(child_id)
                if not child:
                    errors.append(f"missing alternative node: {child_id}")
                    continue
                child_resource = self._resource_id(child)
                if child_resource:
                    if child_resource in seen_resources:
                        errors.append(f"duplicate resource id: {child_resource}")
                    seen_resources.add(child_resource)
        main_payloads = [
            {"step": tree.nodes[node_id].step.model_dump(mode="json")}
            for node_id in tree.main_node_ids
            if tree.nodes.get(node_id) and tree.nodes[node_id].step
        ]
        errors.extend(self.quality_validator.validate_main_payloads(main_payloads))
        return errors

    def _resource_id(self, node) -> str:
        if not node or not node.step:
            return ""
        return node.step.poi_id or node.step.restaurant_id or ""

    def _requires_resource_id(self, step_type: str) -> bool:
        return step_type in {"activity", "restaurant", "meal"}

