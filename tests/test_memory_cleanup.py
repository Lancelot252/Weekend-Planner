import json

from scripts.clean_public_copy_memory import clean_memory_tree


def test_clean_public_copy_memory_rewrites_internal_generation_copy(tmp_path):
    json_path = tmp_path / "plans" / "p_001.json"
    json_path.parent.mkdir()
    json_path.write_text(
        json.dumps(
            {
                "summary": "按时间窗补入一次正餐节点。",
                "node": {"differentiation": "补入必需正餐节点"},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    markdown_path = tmp_path / "plans" / "node.md"
    markdown_path.write_text("这里包含按时间窗补入一次正餐节点。", encoding="utf-8")

    result = clean_memory_tree(tmp_path)

    assert result["changed_files"] == 2
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["summary"] == "已为本次行程补充用餐安排，保证行程覆盖用餐时间。"
    assert payload["node"]["differentiation"] == "补充用餐安排"
    assert "按时间窗补入一次正餐节点" not in markdown_path.read_text(encoding="utf-8")
