"""座位级借座台账。

每个待发班次按车容生成带唯一编号的座位清单。班次自己的预测需求与风险
准备先占座，剩余座位才允许借出；座位一经借出即从可借池移除，结构上
保证同一座位不会借给两班。借座只在同线路（zone）、发车间隔相近的
班次之间发生。
"""
from dataclasses import dataclass, field
from math import ceil

from ..joint_risk.service import NEAR_HEADWAY_WINDOW


@dataclass(frozen=True)
class Seat:
    ticket: str          # 所属班次
    zone: str            # 线路
    number: int          # 班内座位号（1 起）
    code: str            # 全局唯一座位编号

    @staticmethod
    def encode(ticket, number):
        return f'{ticket}#S{number:02d}'


@dataclass(frozen=True)
class SeatLoan:
    seat: Seat
    lender: str          # 借出班次
    borrower: str        # 借入班次
    zone: str

    def as_row(self):
        return {'seat': self.seat.code, 'lender': self.lender,
                'borrower': self.borrower, 'zone': self.zone}


@dataclass
class SeatLedger:
    capacity_per_bus: int
    own_demand: dict                      # ticket -> 本班自留座位数
    available: dict = field(default_factory=dict)   # ticket -> 可借座位列表
    loans: list = field(default_factory=list)       # list[SeatLoan]

    @classmethod
    def build(cls, candidates, risk, bus_capacity):
        """candidates: 含 ticket/zone/value/headway/held 的候选对象。"""
        own_demand = {}
        available = {}
        for item in candidates:
            if item.held:
                # 复核班次不参与借座：既不借出也不借入。
                continue
            # 无短缺的班次同样纳入台账：它们正是空座的出借方。
            reserve = risk.reserve_for(item.zone) if risk.available else 0.0
            kept = min(bus_capacity, ceil(item.value + reserve))
            own_demand[item.ticket] = kept
            spare = max(0, bus_capacity - kept)
            available[item.ticket] = [
                Seat(item.ticket, item.zone, number, Seat.encode(item.ticket, number))
                for number in range(kept + 1, kept + spare + 1)]
        return cls(bus_capacity, own_demand, available, [])

    def nearby_lenders(self, borrower):
        """同线路、发车间隔相近、且仍有可借座位的班次。"""
        result = []
        for ticket, seats in self.available.items():
            if ticket == borrower.ticket or not seats:
                continue
            seat = seats[0]
            if seat.zone != borrower.zone:
                continue
            if abs(borrower.headway - self._headway[ticket]) <= NEAR_HEADWAY_WINDOW:
                result.append(ticket)
        # 班距最近优先，再按单号保证确定性。
        result.sort(key=lambda ticket: (abs(borrower.headway - self._headway[ticket]), ticket))
        return result

    def lend(self, borrower, amount):
        """从近邻班次逐座借出，返回实际借到的座位列表；座位立即出库。"""
        granted = []
        for lender in self.nearby_lenders(borrower):
            while len(granted) < amount and self.available[lender]:
                seat = self.available[lender].pop(0)
                loan = SeatLoan(seat, lender, borrower.ticket, borrower.zone)
                self.loans.append(loan)
                granted.append(loan)
        return granted

    def lendable_seats(self, ticket):
        return len(self.available.get(ticket, ()))

    def loans_for(self, ticket):
        return [loan for loan in self.loans if loan.borrower == ticket]

    def loans_from(self, ticket):
        return [loan for loan in self.loans if loan.lender == ticket]

    def attach_headway(self, headway):
        self._headway = dict(headway)
