"""同线路近班联合偏低风险。

用截点前确认的留出样本（holdout）回答一个问题：当 A 班预测偏低时，
同一线路、发车间隔相近的 B 班是否也倾向同时偏低。晚到样本（截点后才
确认实绩）在收单阶段已被剥离，不参与本模块的任何统计。

所有阈值与样本计数都写在返回的依据里，保证凭证可复现。
"""
from collections import defaultdict
from dataclasses import dataclass
from math import ceil

from ..ridership_forest.service import predict

# 近班窗口：归一化发车间隔读数之差不超过该值（分钟口径）。
NEAR_HEADWAY_WINDOW = 15.0
# 联合事件有效所需的最少留出条数与近班配对数（沿用契约“少于八条无有效不确定度”）。
MIN_AUDIT = 8
MIN_PAIRS = 8
# 单班误差准备取留出绝对误差的高分位。
RESERVE_QUANTILE = 0.9
# 联合概率超出该值时不允许仅靠借座兑现，必须派备用车。
JOINT_LOAN_CEILING = 0.5


@dataclass(frozen=True)
class JointRisk:
    available: bool
    reason: str | None
    audit_size: int
    pair_count: int
    marginal: dict
    joint_probability: float
    joint_brier: float | None
    reserves: dict
    window: float
    basis: dict

    def reserve_for(self, zone):
        return self.reserves.get(zone, self.reserves.get('__global__', 0.0))

    def marginal_under(self, zone):
        return self.marginal.get(zone, self.marginal.get('__global__', 0.0))


def _quantile90(values):
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, ceil(RESERVE_QUANTILE * (len(ordered) + 1)) - 1)
    return round(ordered[index], 5)


def assess_joint_risk(model, audit_rows):
    """从留出样本估计同线路近班同时偏低的联合概率。"""
    audit_rows = tuple(audit_rows)
    size = len(audit_rows)
    basis = {'min_audit': MIN_AUDIT, 'min_pairs': MIN_PAIRS,
             'near_headway_window': NEAR_HEADWAY_WINDOW,
             'joint_loan_ceiling': JOINT_LOAN_CEILING}
    if size < MIN_AUDIT:
        return JointRisk(
            available=False, reason='留出样本少于八条，联合风险不可用，禁止借座',
            audit_size=size, pair_count=0, marginal={}, joint_probability=1.0,
            joint_brier=None, reserves={}, window=NEAR_HEADWAY_WINDOW, basis=basis)

    under_flag = {}
    under_errors = defaultdict(list)   # 只收集偏低方向（actual - pred > 0）
    all_abs_errors = []
    by_zone = defaultdict(list)
    by_day_zone = defaultdict(list)
    for row in audit_rows:
        value = predict(model, row).value
        error = row.actual - value
        all_abs_errors.append(abs(error))
        under_flag[row.ticket] = error > 0
        if error > 0:
            under_errors[row.zone].append(error)
        by_zone[row.zone].append(row)
        by_day_zone[(row.zone, row.observed.date())].append(row)

    # 边际偏低率（按线路），小样本线路同时给出全局率兜底。
    global_under = sum(under_flag.values()) / size
    marginal = {zone: round(sum(under_flag[r.ticket] for r in rows) / len(rows), 6)
                for zone, rows in by_zone.items()}
    marginal['__global__'] = round(global_under, 6)
    basis['marginal_brier'] = round(
        sum((global_under - (1.0 if under_flag[r.ticket] else 0.0)) ** 2
            for r in audit_rows) / size, 6)

    # 座位误差准备：偏低方向误差的 90 分位；线路样本不足时回退全局。
    reserves = {'__global__': _quantile90(all_abs_errors)}
    for zone, rows in by_zone.items():
        zone_errors = under_errors.get(zone, [])
        reserves[zone] = _quantile90(zone_errors) if len(zone_errors) >= 4 else reserves['__global__']

    # 同线路、同日、发车间隔相近的班次两两配对，联合事件=两班同时偏低。
    pairs = []
    for (zone, _day), rows in by_day_zone.items():
        for i in range(len(rows)):
            for j in range(i + 1, len(rows)):
                a, c = rows[i], rows[j]
                if abs(a.readings[2] - c.readings[2]) <= NEAR_HEADWAY_WINDOW:
                    event = 1.0 if under_flag[a.ticket] and under_flag[c.ticket] else 0.0
                    pairs.append((zone, a.ticket, c.ticket, event))

    pair_count = len(pairs)
    if pair_count < MIN_PAIRS:
        # 配对证据不足：取边际独立估计并做保守上浮，禁止仅凭少量联合样本放宽借座。
        joint = min(1.0, round(global_under ** 2 * 1.5, 6))
        return JointRisk(
            available=False,
            reason=f'近班配对仅 {pair_count} 对（少于 {MIN_PAIRS}），联合证据不足，禁止借座',
            audit_size=size, pair_count=pair_count, marginal=marginal,
            joint_probability=joint, joint_brier=None, reserves=reserves,
            window=NEAR_HEADWAY_WINDOW, basis=basis)

    observed_joint = sum(event for *_, event in pairs) / pair_count
    independent = global_under ** 2  # 独立基线，用于暴露近班相依性
    joint_probability = round(max(observed_joint, independent), 6)
    joint_brier = round(joint_probability ** 2 * (1 - observed_joint)
                        + (1 - joint_probability) ** 2 * observed_joint, 6)
    basis.update({'observed_joint_rate': round(observed_joint, 6),
                  'independent_rate': round(independent, 6)})
    return JointRisk(
        available=True, reason=None, audit_size=size, pair_count=pair_count,
        marginal=marginal, joint_probability=joint_probability,
        joint_brier=joint_brier, reserves=reserves,
        window=NEAR_HEADWAY_WINDOW, basis=basis)


def loan_allowed(risk):
    """借座可用性闸门：风险证据有效且联合概率未越过保守上限。"""
    return risk.available and risk.joint_probability <= JOINT_LOAN_CEILING
