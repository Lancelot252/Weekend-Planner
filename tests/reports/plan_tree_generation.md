# 计划生成树增量显示与动态深度测试报告

## 测试时间

2026-05-06

## 测试范围

- 后端计划树生成、节点选择、动态最大深度控制。
- 前端计划生成页构建检查。
- 前后端计划树契约检查。

## 执行结果

| 命令 | 结果 |
| --- | --- |
| `python -m pytest tests\test_plan_tree.py tests\test_frontend_contract.py` | 通过，5 个用例全部成功 |
| `npm.cmd run build` | 通过，Vite 构建成功 |

## 说明

- `npm run build` 在当前 PowerShell 环境中会被执行策略拦截 `npm.ps1`，因此改用 `npm.cmd run build`。
- 首次在沙箱内运行 Vite 构建时，`esbuild` 子进程出现 `spawn EPERM`，按权限流程升级后重新执行并通过。
- 新增用例覆盖短时计划 `duration_hours=2` 时的最大深度为 2，并验证达到最大深度后不会继续生成第 3 层子节点。
