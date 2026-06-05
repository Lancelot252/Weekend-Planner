# 2026-05-14 正餐节点测试报告

## 执行命令

1. `python -m pytest tests\test_parser.py tests\test_plan_tree.py tests\test_frontend_contract.py -q`
2. `npm.cmd run build`

## 结果

- Python 定向回归：通过，`22 passed`。
- 前端生产构建：通过，Vite 成功输出 `dist/`。

## 覆盖点

- 解析层：显式午餐、显式晚餐、显式不就餐。
- 主链层：覆盖午餐窗口时自动生成一次午餐；覆盖午晚餐双窗口时各生成一次；显式不就餐时不生成 `meal`。
- 契约层：时间线节点集合已支持 `meal`，前端契约测试通过。

## 备注

- 构建过程中发现 `frontend/src/App.vue` 需要按 UTF-8 安全方式修改，否则容易引入模板乱码。当前已恢复并重新验证通过。

## 二次修正回归

- 新增断言：`meal` 主节点的备选节点必须全部为同一 `meal_slot` 的 `meal`。
- 新增断言：覆盖午晚餐双窗口时，主链时间线中 `meal` 节点总数必须恰好为 2，不允许重复晚餐或重复午餐。
- 本轮回归结果：
  - `python -m pytest tests\test_parser.py tests\test_plan_tree.py tests\test_frontend_contract.py -q` -> `23 passed`
  - `npm.cmd run build` -> 通过
