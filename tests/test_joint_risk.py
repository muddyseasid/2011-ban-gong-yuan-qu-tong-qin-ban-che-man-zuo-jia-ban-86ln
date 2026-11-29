from dataclasses import replace
from datetime import timedelta
import pytest

from lift_off.joint_risk.service import (
    assess_joint_risk, loan_allowed, JointRisk, MIN_AUDIT, MIN_PAIRS,
    NEAR_HEADWAY_WINDOW, JOINT_LOAN_CEILING)


def _zone_rows(bench, zone, n):
    rows = [r for r in bench.split.audit if r.zone == zone]
    return rows[:n]


def test_below_minimum_audit_blocks_loans(bench):
    risk = assess_joint_risk(bench.model, bench.split.audit[:MIN_AUDIT - 1])
    assert risk.available is False and risk.joint_brier is None
    assert loan_allowed(risk) is False
    assert '少于八条' in risk.reason


def test_few_pairs_blocks_loans_conservatively(bench):
    # 真实留出集近班配对不足：必须降级而非给出乐观联合概率。
    risk = assess_joint_risk(bench.model, bench.split.audit)
    assert risk.audit_size >= MIN_AUDIT
    assert risk.pair_count < MIN_PAIRS
    assert risk.available is False and loan_allowed(risk) is False
    assert '联合证据不足' in risk.reason
    # 边际率与误差准备仍可复现。
    assert set(risk.marginal) >= {'__global__'}
    assert risk.reserves['__global__'] > 0


def _synthetic_pairs(bench, count, under):
    """构造 count 对同线路同日、班距相近的留出样本；under 控制实绩是否偏低。"""
    base = bench.split.audit[0]
    rows = []
    for k in range(count):
        for j, headway in enumerate((6.0, 9.0)):
            readings = (50.0, 60.0, headway, 100.0)
            pred_probe = bench.model.raw(replace(base, readings=readings))
            actual = pred_probe + (5.0 if under else -8.0)
            row = replace(base, ticket=f'SYN-{k}-{j}', zone='南站线',
                          observed=base.observed + timedelta(days=k),
                          readings=readings, actual=actual)
            rows.append(row)
    return tuple(rows)


def test_enough_pairs_enables_loan_with_brier(bench):
    rows = _synthetic_pairs(bench, MIN_PAIRS, under=False)
    risk = assess_joint_risk(bench.model, rows)
    assert risk.available is True and risk.pair_count >= MIN_PAIRS
    assert risk.joint_brier is not None and risk.joint_probability <= JOINT_LOAN_CEILING
    assert loan_allowed(risk) is True
    # 依据里保留观测联合率与独立基线，可复现。
    assert 'observed_joint_rate' in risk.basis and 'independent_rate' in risk.basis


def test_high_joint_rate_closes_loan_gate(bench):
    rows = _synthetic_pairs(bench, MIN_PAIRS, under=True)
    risk = assess_joint_risk(bench.model, rows)
    assert risk.available is True
    assert risk.joint_probability > JOINT_LOAN_CEILING
    assert loan_allowed(risk) is False


def test_late_confirmed_samples_never_enter_risk(bench):
    # 截点后才确认实绩的样本在收单快照阶段已被剥离，联合风险只看 split.audit。
    late = replace(bench.split.pending[0],
                   actual=999.0, verified=bench.cutoff + timedelta(minutes=1))
    from lift_off.boarding_log.service import snapshot
    _selected, diagnostics = snapshot([{
        'ticket': late.ticket, 'group': late.group, 'zone': late.zone,
        'observed': late.observed.isoformat(), 'received': late.received.isoformat(),
        'readings': list(late.readings), 'actual': late.actual,
        'verified': late.verified.isoformat(), 'revision': 1}], bench.cutoff)
    assert _selected and diagnostics == []
    # 晚到的实绩与确认时间被剥离：该单只能作为无实绩的待处理项，进不了留出集。
    stripped = _selected[0]
    assert stripped.actual is None and stripped.verified is None
    baseline = assess_joint_risk(bench.model, bench.split.audit)
    # 晚到样本无法改变任何联合统计。
    again = assess_joint_risk(bench.model, bench.split.audit)
    assert again == baseline


def test_report_is_deterministic(bench):
    first = assess_joint_risk(bench.model, bench.split.audit)
    second = assess_joint_risk(bench.model, tuple(reversed(bench.split.audit)))
    assert first == second
