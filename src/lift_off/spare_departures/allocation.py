from collections import defaultdict
from itertools import chain
from math import ceil

from ..joint_risk.service import loan_allowed
from ..seat_ledger.service import SeatLedger
from ..settings import SPEC


def order(rows):
    return sorted((row for row in rows if row.eligible), key=lambda row: (-row.score, row.ticket))


def group(rows, attr):
    grouped = defaultdict(list)
    for row in rows:
        grouped[getattr(row, attr)].append(row)
    return grouped


def allocate(rows, cap, partial=False):
    selected = {}
    for row in rows:
        units = min(row.requested, cap) if partial else row.requested
        if 0 < units <= cap:
            selected[row.ticket] = units
            cap -= units
    return selected


def atomic_sets(sets, cap, overhead=0):
    selected = {}
    for members in sets:
        cost = sum(row.requested for row in members) + overhead
        if members and cost <= cap and all(row.eligible for row in members):
            selected.update((row.ticket, row.requested) for row in members)
            cap -= cost
    return selected


def distinct_first(rows, key):
    groups = group(rows, key)
    return list(chain.from_iterable(sorted((members[i] for members in groups.values() if len(members) > i),
                                           key=lambda row: (-row.score, row.ticket))
                                    for i in range(max(map(len, groups.values()), default=0))))


def dispatch_priority(row):
    """班距越长，越难把长队分流到下一班，备用车优先级越高；班距短的班次
    可由近班承接，排序靠后。同分时按短缺量再按单号，保证确定性。"""
    return (row.headway, row.score, row.ticket)


def choose(rows, cap, risk=None, bus_capacity=None):
    """座位级借座 + 班距感知派车。

    返回 (派车额度, 备注, 座位台账)。借座优先于派车；同一座位经台账
    出库后不会再被第二个班次借到。
    """
    bus_capacity = bus_capacity or int(SPEC['bus_seats'])
    selected = {}
    notes = {}
    ledger = None
    eligible_rows = [row for row in rows if not row.held]
    if risk is not None and loan_allowed(risk):
        ledger = SeatLedger.build(eligible_rows, risk, bus_capacity)
        ledger.attach_headway({row.ticket: row.headway for row in eligible_rows})

    ranked = sorted((row for row in rows if row.eligible),
                    key=dispatch_priority, reverse=True)
    for row in ranked:
        shortage = max(0, row.score)
        borrowed = 0
        if ledger is not None:
            loans = ledger.lend(row, shortage)
            borrowed = len(loans)
            if loans:
                notes[row.ticket] = (
                    f'临近同线路班次借出 {borrowed} 座（联合偏低风险 '
                    f'{risk.joint_probability:.3f}），优先借座兑现')
        remaining = shortage - borrowed
        # 备用车按整车座位折算；借座已抹平的短缺不再派车。
        requirement = int(ceil(remaining / bus_capacity)) if remaining > 0 else 0
        if requirement == 0 and shortage > 0:
            notes.setdefault(row.ticket, '临近班次空座已承接，无须加班车')
        if requirement > cap:
            if borrowed:
                notes[row.ticket] = notes.get(row.ticket, '') + '；剩余需求超出备用车额度，排队等候'
            continue
        if requirement:
            selected[row.ticket] = requirement
            cap -= requirement
    return selected, notes, ledger
