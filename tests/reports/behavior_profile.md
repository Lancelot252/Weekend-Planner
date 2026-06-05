# 2026-05-08 账号行为类型画像 BAI 测试报告

## 执行结果

- `python -m pytest tests/test_memory.py tests/test_account_memory.py tests/test_parser.py tests/test_ranker.py tests/test_frontend_contract.py`
  - 结果：20 passed
  - 覆盖：画像计算、风格更新后重算、登录 memory profile 返回、Parser 不覆盖当前意图、Ranker 行为画像 tiebreaker、前端 API 合约。
- `python -m pytest`
  - 结果：51 passed
  - 覆盖：全量 Python 回归，包含计划树、缓存、执行、反馈、LLM fake、mock provider。
- `npm.cmd run build`
  - 结果：通过
  - 覆盖：Vue 模板、生产构建、CSS 打包。
- `python -m json.tool demo_mock\data\users.json`
  - 结果：通过
  - 覆盖：demo 账号 JSON 结构合法。

## 验证缺口

- 浏览器视觉验证未完成：Playwright MCP 需要本机 Chrome，当前环境提示 `Chromium distribution 'chrome' is not found at C:\Users\rog\AppData\Local\Google\Chrome\Application\chrome.exe`。
- 已启动前端 dev server 并确认 `http://127.0.0.1:5173` 返回 HTTP 200；视觉检查需在安装 Chrome 或配置 Playwright 浏览器后补做。
