# 学生成绩预警预测系统

基于 Django 的教师/教务双角色学业风险预警系统，覆盖 CSV 导入、截止时点特征快照、模型训练与比较、风险预测、教师干预、期末回验和范围报表。

下载的导入模板和预警导出使用中文业务字段。新模板在学号后包含姓名，姓名必须与该学号对应学生一致；姓名只用于导入校验，不进入特征快照。导入同时兼容旧英文模板和旧中文无姓名模板。

## 本地运行

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo_data
.venv/bin/python manage.py runserver
```

如果本地已有旧演示数据，可清空业务演示数据后重新生成计算机专业课程和真实感学生姓名：

```bash
.venv/bin/python manage.py seed_demo_data --reset --yes
```

`--reset` 仅适用于可丢弃的本地演示数据库。

本地演示账号：

- 教师：`teacher-demo` / `demo123456`
- 教务：`admin-demo` / `demo123456`

## 训练三种模型

训练命令一次训练并比较逻辑回归、随机森林和 XGBoost。运行前需要：

- 已有校验通过的过程数据批次和特征快照。
- 已有对应的历史期末结果。
- 训练数据同时包含及格和不及格样本。
- 最后一个学期至少有 4 名学生，用于建立独立测试集。

本地演示环境可先刷新数据：

```bash
.venv/bin/python manage.py seed_demo_data --reset --yes
```

执行训练：

```bash
.venv/bin/python manage.py train_models \
  --username admin-demo \
  --seed 42 \
  --estimators 100
```

命令会创建三个“已评估”模型版本，根据验证集选出最优模型，并只为该模型计算最终测试集指标。训练完成后，使用教务管理员登录“模型中心”，点击目标模型的“启用”按钮。

`--estimators` 控制随机森林和 XGBoost 的树数量；提高该值会增加训练时间。V1 不进行压力、并发或 P95 性能测试。

## 验证

```bash
.venv/bin/python manage.py test
.venv/bin/python manage.py check
.venv/bin/python manage.py makemigrations --check --dry-run
```

单机 5,000 条记录冒烟验收：

```bash
.venv/bin/python manage.py run_acceptance_smoke --output artifacts/phase9/smoke.json
```

该命令用于空数据库，不会进行压力、并发或 P95 测试。

## Docker Compose

```bash
docker compose up --build -d
docker compose exec web python manage.py seed_demo_data
```

应用地址：http://127.0.0.1:8000/

数据库和模型产物持久化在 Compose 卷 `app_data` 中。部署变量、健康检查和操作说明见 [docs/OPERATIONS.md](docs/OPERATIONS.md)。

## 验收

P0 验收矩阵和证据见 [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md)。
