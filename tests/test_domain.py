from dataclasses import replace
from lift_off.settings import SPEC
from lift_off.spare_departures.allocation import choose
from lift_off.spare_departures.business import evaluate
from lift_off.spare_departures.service import Candidate


def candidate(ticket, group, score, units=1, route='普通', held=None, raw=(0,0,0,0), zone=None):
    return Candidate(ticket, group, zone or SPEC['zones'][0], .5, raw, score, units, route, held, None)


def test_field_rule_with_known_readings(bench):
    record = bench.split.pending[0]
    assert evaluate(record,(.8,.8,.1,.5),47,44,0)[1:3] == (1,'短间隔联动')


def test_domain_allocation_with_exact_expected_tasks():
    rows = [candidate('a','g',35,raw=(1,1,5,1)),candidate('b','g',30,raw=(1,1,8,1)),candidate('c','g',-37,units=0,raw=(1,1,8,1))]
    assert choose(rows, 2) == ({'b':1},{'a':'临近班次空座已承接，无须加班车'})
    assert choose(list(reversed(rows)), 2) == ({'b':1},{'a':'临近班次空座已承接，无须加班车'})
