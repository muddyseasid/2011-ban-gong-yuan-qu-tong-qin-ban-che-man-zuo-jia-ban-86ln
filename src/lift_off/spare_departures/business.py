from math import ceil
from ..settings import SPEC


def evaluate(row, signals, y, limit, slack):
    a, b, c, d = signals
    shortage = y - limit
    bus_seats = SPEC['bus_seats']
    return shortage, max(0, ceil(shortage / bus_seats)), '短间隔联动' if c < .32 else '加开班车', None
