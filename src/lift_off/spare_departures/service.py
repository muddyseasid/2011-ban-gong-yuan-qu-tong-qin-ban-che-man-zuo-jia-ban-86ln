from dataclasses import dataclass, replace

from ..settings import SPEC
from ..ridership_forest.service import predict
from .allocation import choose, group


@dataclass(frozen=True)
class Candidate:
    ticket: str
    group: str
    zone: str
    value: float
    raw: tuple[float, ...]
    score: float
    requested: int
    route: str
    held: str | None
    headway: float

    @property
    def eligible(self):
        return not self.held and self.requested > 0


def wanted(row, result, limit, slack):
    from .business import evaluate
    normalized = tuple((value - low) / (high - low)
                       for value, (low, high) in zip(row.readings, SPEC['ranges']))
    score, requested, route, held = evaluate(row, normalized, result.value, limit, slack or 0)
    if result.novelty and not held:
        held = result.novelty
    return Candidate(row.ticket, row.group, row.zone, result.value, row.readings,
                     round(score, 6), int(requested), route, held,
                     float(row.readings[2]))


def assemble(rows, model, capacity, limit, slack, risk=None, bus_capacity=None):
    bus_capacity = bus_capacity or int(SPEC['bus_seats'])
    candidates = [wanted(row, predict(model, row), limit, slack) for row in rows]
    notes = {}
    if SPEC['code'] in {'2007', '2009'}:
        grouped = group(candidates, 'group')
        for row in candidates:
            members = grouped[row.group]
            if len(members) != 2 or any(member.held for member in members):
                notes[row.ticket] = '同组证据不完整或仍有异常'
        candidates = [replace(row, held=row.held or notes.get(row.ticket)) for row in candidates]
    decision = choose(candidates, capacity, risk=risk, bus_capacity=bus_capacity)
    approved, notes, ledger = decision
    overhead = 2 * len({row.group for row in candidates if approved.get(row.ticket)}) if SPEC['code'] == '2013' else 0
    if any(qty < 0 for qty in approved.values()) or sum(approved.values()) + overhead > capacity:
        raise RuntimeError('计划超出本班额度')
    output = []
    for row in sorted(candidates, key=lambda item: (-item.score, item.ticket)):
        qty = approved.get(row.ticket, 0)
        if qty and (not row.eligible or qty > row.requested):
            raise RuntimeError('业务规则发出了无效资源')
        borrowed = ledger.loans_for(row.ticket) if ledger is not None else []
        lent = ledger.loans_from(row.ticket) if ledger is not None else []
        loan_rows = [loan.as_row() for loan in borrowed]
        if loan_rows and not qty:
            status = '已分流'
        elif row.held:
            status = '复核'
        elif qty:
            status = '已安排'
        elif row.requested:
            status = '等候'
        else:
            status = '观察'
        reason = (row.held or notes.get(row.ticket)
                  or (row.route if qty else ('能力不足或组合约束未满足' if row.requested else '当前无需调度')))
        output.append({'ticket': row.ticket, 'zone': row.zone, 'group': row.group, 'status': status,
                       'prediction': row.value, 'score': row.score, 'requested': row.requested,
                       'units': qty, 'reason': reason, 'readings': list(row.raw), 'route': row.route,
                       'headway': row.headway,
                       'borrowed_seats': loan_rows,
                       'lent_seats': [loan.as_row() for loan in lent],
                       'spare_seats': ledger.lendable_seats(row.ticket) if ledger is not None else 0})
    return output
