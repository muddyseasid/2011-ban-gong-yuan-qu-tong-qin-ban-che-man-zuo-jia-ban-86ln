# 办公园区通勤班车满座加班

园区班车调度员使用本工程处理待发班次。模型输出上车需求（人），再结合现场证据决定本班资源去向。

## 运行

```sh
docker compose up --build -d
docker compose exec -T app pytest -q
docker compose exec -T app python -m lift_off.cli audit
docker compose exec -T app python -m lift_off.cli preview
docker compose exec -T app python -m lift_off.cli export
```

工作台位于 `http://127.0.0.1:21811/`。 接口说明见 `/docs`。Docker 以外可安装 `requirements.txt` 并设置 `PYTHONPATH=src`。不联网下载模型或样本。演练样本由确定性程序合成，与任何真实客户、资产和生产记录无关。

## 交班

- 只对超出原始车容的班次投放备用车。
- 发车过近的同线路班次合并核算可分流空座。借座仅在同线路近班间发生，座位带唯一编号、借出即出库，不会一座两借；接车班先自留预测需求与风险准备。
- 同线路近班“同时偏低”的联合概率与 Brier 由截点前确认的留出样本估计；证据不足（留出<8 条或近班配对<8 对）或概率越限时关闭借座。晚到样本不参与当班重算。
- 只剩少量备用车时，系统结合预测短缺量与发车间隔排序：长班距长队等不起、优先派车，短班距班次由近班借座分流。全靠借座兑现也可零备用车签发。
- 凭证 `evidence` 记录逐座借出去向与联合风险依据（样本量、配对数、概率、Brier、阈值）及训练指纹，预测与计划可复现。
- 在预览中检查复核卡、模型留出验证和已安排数量。签发须传该预览指纹以及当前签发指纹。重复签发回读原凭证，旧版本与并行写入发生冲突时保留最新记录。
- `GET /api/profile` 查看隔离记录，`GET /api/model/audit` 查看训练与留出验证，`GET /api/tickets/{ticket}` 回查观测源。`GET /api/plan` 预览，`POST /api/plan/issue` 签发。`GET /api/export` 下载清单，`GET /api/compare?capacity=0` 回读额度变更在各区域的调入调出。单据依据显示测量扰动对预测的影响。

[业务契约](docs/SPEC.md) · [模块与测试](docs/DEPTH.md) · [交班与回放](docs/OPERATIONS.md)
