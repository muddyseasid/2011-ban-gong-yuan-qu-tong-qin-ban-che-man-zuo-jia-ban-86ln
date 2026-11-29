from dataclasses import replace
from lift_off.settings import SPEC
from lift_off.spare_departures.allocation import choose, dispatch_priority
from lift_off.spare_departures.business import evaluate
from lift_off.spare_departures.service import Candidate
from lift_off.joint_risk.service import JointRisk, JOINT_LOAN_CEILING, NEAR_HEADWAY_WINDOW


def candidate(ticket, group, score, units=1, route='普通', held=None, raw=(0, 0, 0, 0), zone=None,
              value=None):
    # value=预测上车需求：默认按短缺反推，使高需求班自身没有可借空座。
    bus_seats = SPEC['bus_seats']
    if value is None:
        value = max(0.0, bus_seats + score)
    return Candidate(ticket, group, zone or SPEC['zones'][0], value, raw, score, units, route, held,
                     float(raw[2]))


def risk(available=True, joint=0.1):
    return JointRisk(
        available=available, reason=None, audit_size=20, pair_count=12,
        marginal={'__global__': .25}, joint_probability=joint, joint_brier=.05,
        reserves={'__global__': 0.0}, window=NEAR_HEADWAY_WINDOW,
        basis={'joint_loan_ceiling': JOINT_LOAN_CEILING})


def test_field_rule_with_known_readings(bench):
    record = bench.split.pending[0]
    assert evaluate(record, (.8, .8, .1, .5), 47, 44, 0)[1:3] == (1, '短间隔联动')


def test_loan_covers_shortage_without_bus():
    # c 班预测仅 0 人（score=-37），整辆车 36 座都可借；a 班短缺 20、b 班短缺 16，
    # 合计 36 座正好由 c 班借座兑现，派车额度为零（全靠借座即可签发）。
    rows = [candidate('a', 'g', 20, raw=(1, 1, 5, 1)),
            candidate('b', 'g', 16, raw=(1, 1, 8, 1)),
            candidate('c', 'g', -37, units=0, raw=(1, 1, 8, 1))]
    selected, notes, ledger = choose(rows, 2, risk=risk())
    assert ledger is not None
    borrowed = [loan.as_row() for loan in ledger.loans]
    # 36 个座位全部出库，且每个座位编号只出现一次（不会借给两班）。
    assert len({row['seat'] for row in borrowed}) == len(borrowed) == 36
    assert all(row['lender'] == 'c' for row in borrowed)
    assert selected == {}
    assert all('借出' in text for text in notes.values())


def test_fully_covered_by_loan_needs_no_bus():
    # 出借班可借 36 座，借入班只缺 20，全部借座兑现，零派车即可签发。
    rows = [candidate('a', 'g', 20, raw=(1, 1, 5, 1)),
            candidate('c', 'g', -37, units=0, raw=(1, 1, 8, 1))]
    selected, notes, ledger = choose(rows, 2, risk=risk())
    assert selected == {}
    assert len(ledger.loans) == 20
    assert '借出 20 座' in notes['a']


def test_same_seat_is_never_lent_twice():
    # 出借班预测 31 人（score=-5），自留 31 座、只有 5 个可借座位；
    # 两个借入班各缺 10，座位出库后第二个班一个都借不到。
    rows = [candidate('lender', 'g', -5, units=0, raw=(1, 1, 8, 1)),
            candidate('x', 'g', 10, raw=(1, 1, 11, 1)),   # 班距差 3，且班距更长先处理
            candidate('y', 'g', 10, raw=(1, 1, 24, 1))]   # 班距差 16，超出近班窗口
    _selected, _notes, ledger = choose(rows, 5, risk=risk())
    codes = [loan.seat.code for loan in ledger.loans]
    assert len(codes) == len(set(codes)) == 5
    by_borrower = {}
    for loan in ledger.loans:
        by_borrower.setdefault(loan.borrower, 0)
        by_borrower[loan.borrower] += 1
    assert by_borrower == {'x': 5}  # 只有 x 在近班窗口内，借走全部空座；y 无法重复借同一批座


def test_risk_gate_blocks_loan_and_falls_back_to_bus():
    rows = [candidate('a', 'g', 35, raw=(1, 1, 5, 1)),
            candidate('c', 'g', -37, units=0, raw=(1, 1, 8, 1))]
    selected, notes, ledger = choose(rows, 2, risk=risk(available=False, joint=1.0))
    assert ledger is None and 'a' in selected and not notes
    # 联合概率越过保守上限，即使 available=True 也不借座。
    selected2, _notes2, ledger2 = choose(rows, 2, risk=risk(available=True, joint=.8))
    assert ledger2 is None and selected2 == {'a': 1}


def test_long_headway_gets_bus_priority_over_short_headway():
    # 只剩一辆备用车（36 座额度按整车计 1）：长班距的长队等不起，优先派车。
    rows = [candidate('near', 'g', 35, raw=(1, 1, 5, 1)),
            candidate('far', 'g', 35, raw=(1, 1, 48, 1))]
    selected, _notes, _ledger = choose(rows, 1, risk=risk(available=False, joint=1.0))
    assert selected == {'far': 1}
    assert dispatch_priority(rows[1]) > dispatch_priority(rows[0])


def test_choose_is_order_independent():
    rows = [candidate('a', 'g', 35, raw=(1, 1, 5, 1)),
            candidate('b', 'g', 30, raw=(1, 1, 8, 1)),
            candidate('c', 'g', -37, units=0, raw=(1, 1, 8, 1))]
    first = choose(rows, 2, risk=risk())
    second = choose(list(reversed(rows)), 2, risk=risk())
    assert (first[0], first[1]) == (second[0], second[1])
    assert [loan.as_row() for loan in first[2].loans] == [loan.as_row() for loan in second[2].loans]
