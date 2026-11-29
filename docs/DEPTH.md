# AI/ML · 传统 ML 深度登记

## 功能模块

| 模块 | 责任 | 依赖 | 核心文件 | 测试文件 |
| --- | --- | --- | --- | --- |
| M1 | 可追溯收单与修订 | 无 | `src/lift_off/boarding_log/service.py` | `tests/test_intake.py` |
| M2 | 训练和在线特征投影 | M1 | `src/lift_off/crowd_features/service.py` | `tests/test_features.py` |
| M3 | 拟合及偏离识别 | M2 | `src/lift_off/ridership_forest/service.py` | `tests/test_model.py` |
| M4 | 时间留出与误差估计 | M3 | `src/lift_off/departure_replay/service.py` | `tests/test_review.py` |
| M5 | 业务约束及资源安排 | M3 | `src/lift_off/spare_departures/service.py` | `tests/test_planning.py` |
| M6 | 发布台账及版本回读 | M1 | `src/lift_off/dispatch_ledger/service.py` | `tests/test_ledger.py` |

## 深度登记

| 编号 | 现场风险 | 预期 | 核心文件 | 复现测试 |
| --- | --- | --- | --- | --- |
| TRAP-20 | 同号修订冲突 | 最高版本冲突后整单隔离 | `src/lift_off/boarding_log/service.py` | `tests/test_intake.py::test_conflicting_latest_is_quarantined` |
| TRAP-42 | 未来资料污染训练 | 留出期开始之后确认的实绩无法进入训练 | `src/lift_off/departure_replay/service.py` | `tests/test_review.py::test_future_label_cannot_train` |
| TRAP-43 | 空评估分组 | 空留出保留空指标 | `src/lift_off/departure_replay/service.py` | `tests/test_review.py::test_empty_holdout_has_no_loss` |
| TRAP-44 | 新作业区高分误放 | 未知区域有显式复核原因 | `src/lift_off/ridership_forest/service.py` | `tests/test_model.py::test_new_zone_is_distinct` |
| TRAP-53 | 批量推理受相邻行影响 | 输入顺序影响不了同一单项预测 | `src/lift_off/ridership_forest/service.py` | `tests/test_model.py::test_prediction_is_independent` |
| TRAP-54 | 重算读取旧特征快照 | 更改观测数值后特征向量重新投影 | `src/lift_off/crowd_features/service.py` | `tests/test_features.py::test_changed_readings_are_reflected` |
| TRAP-24 | 资源超账 | 零额度不产生安排量 | `src/lift_off/spare_departures/service.py` | `tests/test_planning.py::test_zero_capacity_cannot_allocate` |
| TRAP-26 | 重试重复签发 | 重复签发返回原凭证 | `src/lift_off/dispatch_ledger/service.py` | `tests/test_ledger.py::test_duplicate_issue_keeps_first_receipt` |
