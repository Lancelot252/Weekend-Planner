# AI_Hackathon Demo 交付说明

本目录汇总 Demo 交付所需文件，覆盖命令行与 Web UI 两种演示方式。

## 目录结构

- `code/src/`：Python Agent、Planning/Execution/Monitor 图、Tool 封装与校验器。
- `code/src/tools/`：完整 Tool 实现代码，包括 POI、餐厅、可用性、订座、打车、消息和高德路线客户端。
- `code/demo_mock/`：Mock API 与模拟外部数据，包含广州 POI、餐厅、天气、路线、可用性与运行时状态。
- `code/server/`：Node API 网关，包含 `/api/plan`、`/api/execute`、`/api/demo-mock`、`/api/amap` 等路由。
- `code/frontend/`：Vue Web UI 源码。
- `scripts/`：命令行/API Demo 验证脚本。
- `design/`：两页以内设计文档 LaTeX 源文件、PDF 和验证报告。
- `root/`：根目录运行入口、依赖和示例配置。

## 命令行 Demo

从仓库根目录运行：

```powershell
python scripts\direct_demo_request_test.py
```

该脚本覆盖 `plan -> node -> select -> execute -> reevaluate -> feedback` 主链路，并使用 `demo_mock/` 数据作为外部 API 模拟层。

## Web UI Demo

从仓库根目录运行：

```powershell
.\quick-start.ps1
```

默认入口：

- API: `http://127.0.0.1:3000`
- Web UI: `http://127.0.0.1:5173`

前端高德 JS Key 请基于 `code/frontend/.env.example` 创建本地 `.env`，不要把真实 Key 提交或交付给第三方。

## 设计文档

- `design/13-planning-toolchain-exception-design.tex`
- `design/13-planning-toolchain-exception-design.pdf`

文档控制在 2 页内，说明 Planning 策略、工具调用链路、异常处理机制，以及观测/状态/交付边界。
