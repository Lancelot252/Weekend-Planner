# 2026-04-30 根目录启动脚本测试报告（已压缩）

- 验证 `quick-start.ps1` 在无 E: 盘时不会因固定候选路径报错。
- 验证 `quick-start.local.ps1` 可为当前机器补充本地路径。
- `.gitignore` 已忽略 `quick-start.local.ps1`。
- 修复 `Access is denied` 导致 Vite 未监听 5173 的问题：改用 `node.exe` 直接调用 Vite 入口。
- 验证 API 3000 和前端 5173 健康检查通过。

# 2026-05-11 根目录 macOS 启动脚本测试报告

- 执行 `bash -n quick-start.command`，确认脚本语法通过。
- 执行 `./quick-start.command --check-only --no-install --skip-python-deps --no-browser`，确认参数解析、工具探测、端口检测与命令拼装可运行。
- 初次执行真实启动时，发现脚本错误选用了系统 `python3`，触发 Homebrew Python 的 PEP 668 限制，无法安装依赖。
- 修复后改为优先使用仓库内 `.venv/bin/python`，再进行一次真实启动验证。
- 真实启动过程中发现 `server/node_modules` 缺失且第一次 `npm install` 被沙箱网络限制中断，导致 API 进程因 `express` 缺失退出。
- 补齐 `server/` 依赖后再次执行 `bash quick-start.command --no-browser --no-install`，验证通过：
  - API 健康检查通过：`http://127.0.0.1:3000/api/demo-mock/summary`
  - Frontend 健康检查通过：`http://127.0.0.1:5173`

## 2026-05-12 快速启动 bat 修复验证

### 执行命令

```powershell
cmd /c quick-start.bat -CheckOnly -NoInstall -SkipPythonDeps
cmd /c quick-start.bat -NoInstall -SkipPythonDeps -NoBrowser
cmd /c quick-start.bat -NoInstall -SkipPythonDeps
git diff --check
```

### 结果

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| bat 参数转发 | 通过 | `-CheckOnly` 能正常进入 `quick-start.ps1` 并输出完整命令 |
| 默认浏览器入口 | 通过 | `CheckOnly` 输出 `Browser URL: http://127.0.0.1:3000`，`Vite URL: http://127.0.0.1:5173` |
| bat 实际启动路径 | 通过 | bat 调用中 API 与 Frontend 健康检查均通过，已监听服务会被复用 |
| bat 默认打开路径 | 通过 | 不带 `-NoBrowser` 时输出 `Browser: http://127.0.0.1:3000` 并执行默认浏览器打开动作 |
| 失败可诊断性 | 通过 | bat 增加错误码、入口地址提示和失败暂停，双击失败时不会直接闪退 |
| Git 空白检查 | 通过 | `git diff --check` 无空白错误，仅提示 Windows CRLF 转换 |

## 2026-06-03 macOS 交付前复验

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| 本机环境 | 通过 | macOS 使用仓库 `.venv/bin/python`、Homebrew Node/npm，未切换到 Windows 环境 |
| 直接 demo 测试 | 通过 | `./.venv/bin/python scripts/direct_demo_request_test.py`，覆盖 `plan -> node -> select -> execute -> reevaluate -> feedback` |
| Server npm demo 测试 | 通过 | `npm run --prefix server test:demo-request`，不再依赖裸 `python` |
| Node smoke | 通过 | `npm run --prefix server smoke`，未显式设置 `PYTHON` 时可自动使用 `.venv/bin/python` |
| Python 全量回归 | 通过 | `./.venv/bin/python -m pytest -q`：`297 passed in 30.22s` |
| Demo 数据校验 | 通过 | `./.venv/bin/python scripts/validate_demo_data.py`：`ALL VALIDATIONS PASSED` |
| 前端构建 | 通过 | `npm run build`：Vite production build 成功 |
| macOS 启动检查 | 通过 | `./quick-start.command --check-only --no-install --skip-python-deps --no-browser`，工具、依赖、端口和命令拼装通过 |
| Git 空白检查 | 通过 | `git diff --check` 无输出 |

## 2026-06-03 模块拆分后复验

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| Python 全量回归 | 通过 | `./.venv/bin/python -m pytest -q`：`298 passed in 30.83s` |
| Demo 数据校验 | 通过 | `./.venv/bin/python scripts/validate_demo_data.py`：`ALL VALIDATIONS PASSED` |
| Server demo | 通过 | `npm run --prefix server test:demo-request`，返回 `execute_status: success` |
| Server smoke | 通过 | `npm run --prefix server smoke`，返回 `execute_status: success` |
| 前端构建 | 通过 | `npm run build`，Vite production build 成功 |
| macOS 启动检查 | 通过 | `./quick-start.command --check-only --no-install --skip-python-deps --no-browser` |
| Git 空白检查 | 通过 | `git diff --check` 无输出 |
