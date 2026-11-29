from copy import deepcopy
from dataclasses import replace
from datetime import timedelta

import pytest

from lift_off.boarding_log.service import signature
from lift_off.dispatch_ledger.service import Register
from lift_off.joint_risk.service import assess_joint_risk, MIN_PAIRS
from lift_off.settings import SPEC
from lift_off.spare_departures.service import assemble


def _loan_risk(bench):
    """构造配对充分、联合偏低风险很低的留出集，打开借座闸门。"""
    base = bench.split.audit[0]
    rows = []
    for k in range(MIN_PAIRS):
        for j, headway in enumerate((6.0, 9.0)):
            readings = (50.0, 60.0, headway, 100.0)
            pred = bench.model.raw(replace(base, readings=readings))
            # 实绩紧贴预测且略低：联合偏低率很低，误差准备也很小，留出可借空座。
            rows.append(replace(base, ticket=f'LR-{k}-{j}', zone='南站线',
                                observed=base.observed + timedelta(days=k),
                                readings=readings, actual=pred - 1.0))
    return assess_joint_risk(bench.model, tuple(rows))


def _two_trips(bench, zone='南站线'):
    """一条同线路近班对：一班预测低需求（有空座），一班高需求（短缺）。"""
    pending = bench.split.pending
    lender = replace(next(r for r in pending if r.zone == zone),
                     ticket='LEND-1', readings=(5.0, 8.0, 8.0, 12.0))
    borrower = replace(next(r for r in pending if r.zone == zone),
                       ticket='BORR-1', readings=(120.0, 160.0, 10.0, 240.0))
    return lender, borrower


def test_loan_only_plan_can_be_issued(bench, tmp_path):
    risk = _loan_risk(bench)
    assert risk.available
    lender, borrower = _two_trips(bench)
    rows = assemble((lender, borrower), bench.model, capacity=0,
                    limit=bench.audit and SPEC['limit'], slack=bench.slack, risk=risk)
    by_ticket = {row['ticket']: row for row in rows}
    # 零备用车额度下，借座仍然成立并可签发。
    assert all(row['units'] == 0 for row in rows)
    loans = by_ticket['BORR-1']['borrowed_seats']
    assert loans and all(item['lender'] == 'LEND-1' and item['borrower'] == 'BORR-1'
                         and item['zone'] == '南站线' for item in loans)
    # 出借班自留座位后才借出，可借池递减，座位编号唯一。
    codes = [item['seat'] for item in loans]
    assert len(codes) == len(set(codes))

    plan, fingerprint = bench.preview()  # 用真实预览走完整签发链路
    plan = deepcopy(plan)
    # 注入借座方案，验证台账接受“无派车但有借座”的凭证。
    plan['capacity'] = 0
    plan['allocated'] = 0
    plan['loaned_seats'] = len(loans)
    plan['joint_risk'] = bench._joint_risk_report()
    for row in plan['rows']:
        row['units'] = 0
    plan['rows'][0]['borrowed_seats'] = loans
    key = signature(plan)
    receipt, created = Register(tmp_path / 'r.sqlite3').commit(plan, key, None, '借座签收')
    assert created
    assert receipt.evidence['loaned_seats'] == len(loans)
    assert receipt.evidence['seat_loans'] == loans
    assert receipt.evidence['joint_risk']['basis']


def test_no_loan_when_risk_unavailable_keeps_seat_integrity(bench):
    # 默认真实留出集配对不足：借座关闭，所有 borrowed_seats 为空。
    plan, _ = bench.preview()
    assert plan['joint_risk']['loan_allowed'] is False
    assert all(not row['borrowed_seats'] and not row['lent_seats'] for row in plan['rows'])


def test_lender_keeps_own_predicted_seats(bench):
    risk = _loan_risk(bench)
    lender, borrower = _two_trips(bench)
    from lift_off.seat_ledger.service import SeatLedger
    from lift_off.spare_departures.service import wanted
    from lift_off.ridership_forest.service import predict
    candidates = [wanted(lender, predict(bench.model, lender), SPEC['limit'], bench.slack),
                  wanted(borrower, predict(bench.model, borrower), SPEC['limit'], bench.slack)]
    ledger = SeatLedger.build(candidates, risk, SPEC['bus_seats'])
    ledger.attach_headway({c.ticket: c.headway for c in candidates})
    lender_kept = ledger.own_demand['LEND-1']
    # 出借班先满足自身预测需求（含风险准备上限不超过车容），剩余才进可借池。
    assert lender_kept <= SPEC['bus_seats']
    assert len(ledger.available['LEND-1']) == SPEC['bus_seats'] - lender_kept


def test_single_spare_bus_prefers_long_headway_queue(bench):
    """只剩一辆备用车：长班距的长队等不起（无法就近分流），优先派车。"""
    from lift_off.spare_departures.allocation import choose
    risk = assess_joint_risk(bench.model, bench.split.audit)  # 真实数据借座关闭
    short = replace(bench.split.pending[0], ticket='NEAR', zone='南站线',
                    readings=(120.0, 160.0, 7.0, 240.0))    # 班距 7，可分流
    long = replace(bench.split.pending[0], ticket='FAR', zone='南站线',
                   readings=(120.0, 160.0, 48.0, 240.0))    # 班距 48，等不起
    from lift_off.spare_departures.service import wanted
    from lift_off.ridership_forest.service import predict
    rows = [wanted(r, predict(bench.model, r), SPEC['limit'], bench.slack) for r in (short, long)]
    # 两班各需 2 辆但只剩 2 辆：只够满足一班，应给长班距的 FAR。
    selected, notes, ledger = choose(rows, cap=2, risk=risk)
    assert ledger is None                  # 借座关闭，回退纯派车
    assert selected == {'FAR': 2}         # 唯一可派的备用车给长班距班次
    assert 'NEAR' not in selected


def test_diversion_keeps_next_trip_from_overflow(bench):
    """短班距班次借座时，不能把接车班挤爆：接车班自留座位受风险准备保护。"""
    risk = _loan_risk(bench)
    lender, borrower = _two_trips(bench)
    from lift_off.seat_ledger.service import SeatLedger
    from lift_off.spare_departures.service import wanted
    from lift_off.ridership_forest.service import predict
    candidates = [wanted(r, predict(bench.model, r), SPEC['limit'], bench.slack)
                  for r in (lender, borrower)]
    ledger = SeatLedger.build(candidates, risk, SPEC['bus_seats'])
    ledger.attach_headway({c.ticket: c.headway for c in candidates})
    # 出借数量不得超过其可借池；自身自留座位始终保留。
    grants = ledger.lend(candidates[1], 999)
    assert len(grants) <= SPEC['bus_seats'] - ledger.own_demand['LEND-1']
    assert ledger.lendable_seats('LEND-1') == 0
    # 出库后无剩余座位，第二个借入方拿不到任何座位（不会一座两借）。
    assert ledger.lend(candidates[1], 10) == []
