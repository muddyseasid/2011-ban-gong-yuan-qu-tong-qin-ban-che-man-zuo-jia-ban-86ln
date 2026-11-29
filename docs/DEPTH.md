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
| M7 | 同线路近班联合偏低风险 | M3,M4 | `src/lift_off/joint_risk/service.py` | `tests/test_joint_risk.py` |
| M8 | 座位级借座台账与班距派车 | M5,M7 | `src/lift_off/seat_ledger/service.py`、`src/lift_off/spare_departures/allocation.py` | `tests/test_seat_loans.py`、`tests/test_domain.py` |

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
| TRAP-60 | 一座两借 | 座位出库后唯一，第二班借不到同一座位 | `src/lift_off/seat_ledger/service.py` | `tests/test_seat_loans.py::test_same_seat_is_never_lent_twice` |
| TRAP-61 | 联合证据不足仍放宽借座 | 配对少于八对关闭借座闸门并给出降级原因 | `src/lift_off/joint_risk/service.py` | `tests/test_joint_risk.py::test_few_pairs_blocks_loans_conservatively` |
| TRAP-62 | 接车班被挤爆 | 出借班先自留预测需求与风险准备，剩余才进可借池 | `src/lift_off/seat_ledger/service.py` | `tests/test_seat_loans.py::test_lender_keeps_own_predicted_seats` |
| TRAP-63 | 单辆备用车误投可分流班次 | 长班距长队优先派车 | `src/lift_off/spare_departures/allocation.py` | `tests/test_seat_loans.py::test_single_spare_bus_prefers_long_headway_queue` |
| TRAP-64 | 零派车计划被拒签 | 全靠借座兑现也可签发，凭证含座位去向 | `src/lift_off/dispatch_ledger/service.py` | `tests/test_seat_loans.py::test_loan_only_plan_can_be_issued` |
