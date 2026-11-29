from collections import defaultdict
from itertools import chain
from math import ceil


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


def choose(rows, cap):
    selected = {}
    notes = {}
    empty_seats = {row.ticket: max(0, -row.score) for row in rows if not row.held}
    for row in order(rows):
        nearby = [other for other in rows if other.group == row.group and other.ticket != row.ticket
                  and abs((other.raw[2] - row.raw[2])) <= 6 and not other.held]
        spare = sum(empty_seats[other.ticket] for other in nearby)
        requirement = max(0, ceil((row.score - spare) / 36))
        if requirement > cap:
            continue
        to_transfer = min(row.score, spare)
        for other in sorted(nearby, key=lambda item: (abs(item.raw[2] - row.raw[2]), item.ticket)):
            transferred = min(empty_seats[other.ticket], to_transfer)
            empty_seats[other.ticket] -= transferred
            to_transfer -= transferred
        if not requirement and spare > 0:
            notes[row.ticket] = '临近班次空座已承接，无须加班车'
        if requirement:
            selected[row.ticket] = requirement
            cap -= requirement
    return selected, notes
