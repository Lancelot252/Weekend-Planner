# AI_Hackathon 周末规划 Agent

当前项目运行在 **Demo AI 模式**：

- 前端 Vue 调用真实 Node API。
- Node 通过已配置的 Python 解释器执行 `-m src.main` 调用真实 Python Agent。
- Agent 的决策依赖真实 LLM。
- 仅外部平台能力由 `demo_mock/` 模拟，包括 POI、餐厅、可用性、预订、票务、打车和消息发送。
- 如果 LLM 缺失配置或调用失败，系统会直接返回错误，前端不再伪造本地 mock 计划。

当前 mock 数据边界：餐厅、景点、POI 的实体信息以广州真实 seed + 高德公开导入为底座，最终输出不再包含 synthetic 实体；排队、可用性、天气、路线说明、评论趋势和平台运营信号仍为演示模拟层，用于支撑 AI 方案展示。

## 快速启动

macOS：

```bash
cp config.example.json config.json
# 在 config.json 中填写 llm.api_key / base_url / model
chmod +x quick-start.command
./quick-start.command
```

默认地址：

- 浏览器入口：`http://127.0.0.1:3000`
- 前端开发地址：`http://127.0.0.1:5173`
- Node API：`http://127.0.0.1:3000/api`

## 测试

```bash
./.venv/bin/python -m pytest -q
./.venv/bin/python scripts/validate_demo_data.py
./.venv/bin/python scripts/direct_demo_request_test.py

cd frontend
npm run build

cd ..
npm run --prefix server test:demo-request
npm run --prefix server smoke
```

`npm run test:demo-request` 使用固定测试 LLM fixture，验证 `plan -> node -> select -> execute -> reevaluate -> feedback` 整条链路，且不依赖外部网络。

`npm run smoke` 同样通过 `DEMO_USE_FAKE_LLM=true` 使用固定测试 LLM fixture，验证 Node 到 Python CLI 的调用链路，且不依赖外部网络。

Node 调用 Python 时优先使用环境变量 `PYTHON`；未设置时会使用仓库内 `./.venv/bin/python`，如果虚拟环境不存在则在 macOS 上回退到 `python3`。如果你不用仓库虚拟环境，请显式设置 `PYTHON=/absolute/path/to/python3` 后再运行 Node 服务或 smoke。

如果要运行真实 Demo，请保持 `DEMO_USE_FAKE_LLM` 未设置，并在 `config.json` 中配置可访问的 OpenAI 兼容服务。

## 编码说明

运行时 JSON、Python 标准输出、Node API 响应以及 Vue 源码文件统一使用 UTF-8 编码。如果浏览器在拉取更新后仍显示旧的乱码计划内容，请点击 **新计划** 重新生成；历史保存的旧计划快照里仍可能残留早期错误编码文本。
