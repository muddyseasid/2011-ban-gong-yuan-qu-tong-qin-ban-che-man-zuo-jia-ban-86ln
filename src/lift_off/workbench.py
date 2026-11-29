from dataclasses import asdict
from math import isfinite

from .settings import SPEC
from .boarding_log.service import instant, read_fixture, signature, snapshot
from .crowd_features.service import describe
from .ridership_forest.service import fit, predict
from .ridership_forest.explain import local_probe, training_identity
from .spare_departures.compare import compare
from .departure_replay.service import assess, error_allowance, split_samples
from .joint_risk.service import assess_joint_risk, loan_allowed
from .spare_departures.service import assemble


class Workbench:
    def __init__(self, payload):
        self.payload = payload
        self.cutoff = instant(payload['cutoff'])
        self.rows, self.exceptions = snapshot(payload['tickets'], self.cutoff)
        self.split = split_samples(self.rows, self.cutoff)
        self.model = fit(self.split.train)
        self.audit = assess(self.model, self.split)
        self.audit['training_identity'] = training_identity(self.split.train)
        # 同线路近班联合偏低风险：只用截点前确认的留出样本，晚到样本不进重算。
        self.joint_risk = assess_joint_risk(self.model, self.split.audit)
        self.audit['joint_risk'] = self._joint_risk_report()
        self.slack = error_allowance(self.model, self.split)
        self.source_hash = signature(payload)

    def _joint_risk_report(self):
        risk = self.joint_risk
        return {'available': risk.available, 'reason': risk.reason,
                'audit_size': risk.audit_size, 'pair_count': risk.pair_count,
                'joint_probability': risk.joint_probability,
                'joint_brier': risk.joint_brier, 'marginal': risk.marginal,
                'reserves': risk.reserves, 'window': risk.window,
                'loan_allowed': loan_allowed(risk), 'basis': risk.basis}

    @classmethod
    def fixture(cls):
        return cls(read_fixture())

    def preview(self, capacity=None, limit=None):
        capacity = SPEC['capacity'] if capacity is None else capacity
        limit = SPEC['limit'] if limit is None else limit
        if type(capacity) is not int or not 0 <= capacity <= 1000:
            raise ValueError('作业额度须为 0–1000 的整数')
        if isinstance(limit, bool) or not isinstance(limit, (float, int)) or not isfinite(limit) or limit < 0:
            raise ValueError('业务阈值须为有限非负数')
        if SPEC['kind'] == 'probability' and limit > 1:
            raise ValueError('概率阈值不得大于 1')
        result = assemble(self.split.pending, self.model, capacity, float(limit), self.slack,
                          risk=self.joint_risk, bus_capacity=SPEC['bus_seats'])
        units = sum(row['units'] for row in result)
        loans = sum(len(row['borrowed_seats']) for row in result)
        overhead = 2 * len({row['group'] for row in result if row['units']}) if SPEC['code'] == '2013' else 0
        plan = {'name': SPEC['name'], 'algorithm': SPEC['algorithm'], 'target': SPEC['target'], 'unit': SPEC['unit'],
                'cutoff': self.cutoff.isoformat(), 'source_hash': self.source_hash, 'audit': self.audit,
                'capacity': capacity, 'limit': float(limit), 'allocated': units, 'loaned_seats': loans,
                'bus_seats': SPEC['bus_seats'],
                'joint_risk': self._joint_risk_report(),
                'overhead': overhead, 'resource_use': units + overhead,
                'quarantined': len(self.exceptions), 'rows': result}
        return plan, signature(plan)

    def incident(self, ticket):
        row = next((row for row in self.split.pending if row.ticket == ticket), None)
        if row is None:
            raise LookupError('没有该待处理单据')
        outcome = asdict(predict(self.model, row))
        return {'id': row.ticket, 'group': row.group, 'received': row.received.isoformat(),
                'revision': row.revision, 'measurements': dict(zip(SPEC['features'], row.readings)),
                'model': outcome, 'sensitivity': local_probe(self.model, row)}

    def compare(self, capacity=None, limit=None):
        usual, _ = self.preview()
        adjusted, fingerprint = self.preview(capacity, limit)
        return {'fingerprint': fingerprint, 'comparison': compare(usual, adjusted)}

    def data_profile(self):
        return {'accepted': len(self.rows), 'excluded': self.exceptions, 'cutoff': self.cutoff.isoformat(),
                'features': describe(self.model.frame)}
