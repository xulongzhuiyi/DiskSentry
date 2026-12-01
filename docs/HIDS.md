# HIDS 保留策略（测试服务器）

> 日期：2026-12-01
> 服务器：`139.196.139.148`（SSH 12272）
> 性质：经用户批准，通过宝塔 HIDS 插件官方入口调整保留策略；未直接删除 `high_log.json` 或事件库。

## 1. 产品与数据

| 项目 | 值 |
| --- | --- |
| 产品 | 宝塔 HIDS 插件（`bt_hids`） |
| 服务 | `btpanelhids.service`（`/etc/init.d/btpanelhids`） |
| 进程 | `btpython /www/server/panel/plugin/bt_hids/load_hids.py`（本次 PID 919 未变） |
| 数据目录 | `/www/server/panel/data/hids_data` |
| 日常日志 | `hids_data/log/YYYY-MM-DD.json`；超过 `log_size` 压缩为 `.tar.xz` |
| 高风险日志 | `hids_data/log/high/high_log.json` |
| 配置文件 | `hids_data/logConf.json` |

## 2. 官方维护方式

插件自身实现了日志保留：

- `logConf.json` 字段：
  - `log_size`：单份日常 JSON 的压缩阈值（字节）
  - `log_retention`：保留天数（1–30）
  - `log_max_per_day`：单日最多保留文件数（1–24）
- 面板 API：`/plugin?action=a&name=bt_hids&s=set_log`
- 方法 `bt_hids_main.set_log()`：写入 `logConf.json` → `_cleanup_expired_files()` 立即清理过期文件 → 向运行进程发送 `SIGUSR1` 热加载。
- `high_log.json` 没有手动清空 API；插件在文件超过 **500MB** 时保留最后 **20,000 行** 重写。**不要直接 truncate/删除该文件。**

## 3. 本次调整

| 配置 | 调整前 | 调整后 |
| --- | --- | --- |
| `log_size` | 400MB（419430400） | **100MB（104857600）** |
| `log_retention` | 7 天 | **5 天** |
| `log_max_per_day` | 7 | **3** |

执行方式（官方方法）：

```bash
cd /www/server/panel/plugin/bt_hids
PYTHONPATH=/www/server/panel/plugin/bt_hids:/www/server/panel/class \
  btpython -c "import bt_hids_main; h=bt_hids_main.bt_hids_main(); \
  print(h.set_log({'log_size':104857600,'log_retention':5,'log_max_per_day':3}))"
```

返回：`{'status': True, 'msg': '修改完成'}`。

## 4. 结果

| 项目 | 调整前 | 调整后 |
| --- | --- | --- |
| HIDS 数据总量 | 675M | **500M** |
| 日常日志 | 11-25 26M、11-26 150M、11-27 23M、11-28 24M、11-29 17M、11-30 18M、12-01 21M | 11-27 至 12-01（5 天） |
| 高风险日志 | `high_log.json` 400M | 400M（未直接处理；500MB 自截断） |
| 磁盘 | 20G 已用 / 18G 可用 / 54% | **20G 已用 / 18G 可用 / 53%** |
| HIDS 进程 | PID 919 | PID 919（SIGUSR1 热加载，未重启） |
| 服务 | active | active |

删除的日常日志：`2026-11-25.json`、`2026-11-26.json`（约 176M）。这是插件官方保留策略按 5 天窗口执行的，不是直接删文件。

## 5. 高风险日志说明

`high_log.json` 当前约 400M（低于 500MB 上限）。插件在写入且文件超过 500MB 时会保留最后 20,000 行并重写，属于官方行为。当前没有安全的手动清空入口；不要用 `truncate`、`rm` 或 logrotate `copytruncate` 直接处理，以免破坏 HIDS 事件数据。

如果希望更激进地处理，需要单独评估（例如联系宝塔/产品支持或明确接受事件历史丢失），不在本次范围。

## 6. 回滚

通过同一官方入口改回原值即可：

```python
{'log_size': 419430400, 'log_retention': 7, 'log_max_per_day': 7}
```

注意：已被 5 天策略删除的日常日志**无法恢复**。

## 7. 验证

```bash
cat /www/server/panel/data/hids_data/logConf.json
du -sh /www/server/panel/data/hids_data
ls -lh /www/server/panel/data/hids_data/log/*.json
ps -p $(cat /www/server/panel/data/hids_data/pid.pl) -o pid,etime,cmd=
systemctl is-active btpanelhids
```
