# 消息工具：Mock 短信/通知发送
from __future__ import annotations

# 模拟消息发送，生成 mock message_id
class MessageTool:
    # 返回伪消息 ID 和内容回显
    def send_message(self, target: str, content: str) -> dict:
        return {
            "success": True,
            "message_id": f"MSG_{target}",
            "target": target,
            "content": content,
        }
