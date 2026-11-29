from math import ceil, floor
from ..settings import SPEC


def evaluate(row, signals, y, limit, slack):
    a, b, c, d = signals
    shortage = y - limit
    return shortage, max(0, ceil(shortage / 36)), '短间隔联动' if c < .32 else '加开班车', None
