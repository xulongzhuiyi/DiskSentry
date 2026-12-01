# 宝塔回收站审查（只读）

> 日期：2026-12-01
> 服务器：`139.196.139.148`（SSH 12272）
> 范围：`/.Recycle_bin`，只读盘点；**未删除、未恢复、未移动任何文件**。

## 1. 总览

- 位置：`/.Recycle_bin`，`root:root 700`，位于 `/` 文件系统。
- 总量：**3.7G**，43,782 个文件，16 个顶层条目（13 个目录 + 3 个文件）。
- 顶层条目时间：2026-05-26 至 2026-10-17。
- 当前 `/www/wwwroot` 只有 `python`、`pixhelper-pwa`、`tailwindcss`、`fnos.xu-long.com`、`fnos-acme`、`default`；当前 nginx vhost 也没有下列旧站点。**这些是已移除站点的历史副本，不是当前站点。**

## 2. 条目清单（按大小倒序）

> 名称中 `_bt_` 是宝塔对路径分隔符的编码；下表已还原为原始路径。

| 原始路径（推测） | 大小 | 文件数 | 删除时间 | 内容/判断 |
| --- | --- | --- | --- | --- |
| `/www/wwwroot/chinapeek.com` | **1.9G** | 6 | 2026-07-29 | 主要是 `chinapeek.com_20260725_130504.tar.gz`（2.0G），旧站点压缩包；**不在 10-17 全量备份的恢复日志中** |
| `/www/wwwroot/test.xu-long.com` | **432M** | 14,928 | 2026-10-17 | WordPress 站点，含 wp-content/uploads（PDF、视频等）；恢复日志有该站点，但 MySQL 建库失败 |
| `/www/wwwroot/junhuapeek.com` | **305M** | 5 | 2026-07-25 | 主要是 `junhuapeek.com_20260725_221140.tar.gz`（319M）；**不在恢复日志中** |
| `/www/docker/geoflow` | **290M** | 4,110 | 2026-08-10 | Laravel 项目 + `.git` + `docker-data`（Postgres WAL）+ 日志；代码/数据可能只有这一份 |
| `/www/wwwroot/xu-long.com` | 163M | 5,053 | 2026-10-11 | WordPress；恢复日志有该站点，但 MySQL 建库失败 |
| `/www/wwwroot/geoseosem.cn` | 145M | 5,101 | 2026-10-11 | WordPress；恢复日志有该站点，但 MySQL 建库失败 |
| `/www/wwwroot/wmgeo.cn` | 142M | 4,861 | 2026-10-11 | WordPress；恢复日志有该站点，但 MySQL 建库失败 |
| `/www/wwwroot/wmwangzhan.cn` | 140M | 4,801 | 2026-10-11 | WordPress；恢复日志有该站点，但 MySQL 建库失败 |
| `/www/wwwroot/agentgeo.cn` | 139M | 4,788 | 2026-10-11 | WordPress；恢复日志有该站点，但 MySQL 建库失败 |
| `/www/wwwroot/update.xu-long.com` | 81M | 116 | 2026-06-30 | 主题/插件 zip 下载（zhuiyi-theme、peek-medica、multisitesync 等）；恢复日志有该站点 |
| `/www/wwwroot/test2.xu-long.com/single-solutions-peek-5601g.html` | 72K | 1 | 2026-05-26 | 单页文件 |
| `/www/wwwroot/panel_ssl_site` | 32K | 5 | 2026-10-17 | 面板 SSL 站点占位文件 |
| `/www/wwwroot/test.xu-long.com`（早期碎片） | 24K | 1 | 2026-05-26 | 与 432M 条目同名，但是早期小碎片 |
| `/www/wwwroot/test2.xu-long.com/tailwind-output.css` | 24K | 1 | 2026-05-26 | 单文件 |
| `/www/wwwroot/test2.xu-long.com` | 20K | 4 | 2026-07-16 | 小目录 |
| `/www/wwwroot/新建文本` | 0 | 1 | 2026-06-30 | 空文件 |

## 3. 与 2026-10-17 全量备份的关系

`/www/backup/backup_restore/20261017-1202_1792209727_backup.tar.gz`：

- 大小 2,626,890,060；`backup_task.json` 记录 SHA256（未做校验）。
- `backup_data` 包含：`soft, site, database, wp_tools, ftp, crontab, vmail, ssh, firewall, node, plugin`；`site_id=ALL`、`database_id=ALL`。
- `restore.log` 显示已恢复的站点包括：`xu-long.com`、`geoseosem.cn`、`wmwangzhan.cn`、`wmgeo.cn`、`agentgeo.cn`、`update.xu-long.com`、`test.xu-long.com`、`geoflow.xu-long.com`、`python`、`pixhelper-pwa` 等。
- **但 MySQL 建库大量失败**：`test_xu_long_com`、`xu_long_com`、`geoseosem_cn`、`wmwangzhan_cn`、`wmgeo_cn`、`agentgeo_cn`、`update_xu_long_c` 等均出现“数据库创建失败：用户名或密码错误”。因此**站点文件**可能已备份，**MySQL 数据**不能视为已验证。
- **`chinapeek.com`、`junhuapeek.com` 未出现在恢复日志中**；它们的回收站 tar.gz 可能是仅有的站点文件副本。
- `/www/docker/geoflow` 是 Docker 项目目录（Laravel + Postgres 数据），与恢复日志里的 `geoflow.xu-long.com` PHP 站点不是同一对象；不能据此认为已备份。

## 4. 安全发现

- `restore.log` 含有**明文 MySQL 口令**（本报告不复述具体值）。该文件当前 `root:root 600`，但凭据仍以明文保存。
- 建议（需单独批准）：确认该口令是否仍被任何环境复用；如可能复用，轮换；清理/脱敏 `restore.log`；不要把它复制到其他位置或发给他人。
- 全量备份 `backup_data` 包含 `ssh` 等敏感数据；备份文件应保持 `600 root`，并评估离线/加密存储。

## 5. 建议（未执行）

**不建议整体清空回收站。** 建议按以下顺序处理：

1. **先验证备份**：校验 10-17 全量 tar.gz 的 SHA256、可解压性、站点文件覆盖；单独评估 MySQL 数据是否可恢复。未验证前不要把旧站点视为“已有备份”。
2. **保留/优先核查（约 3.6G）**：
   - `chinapeek.com` 1.9G、`junhuapeek.com` 305M：不在恢复日志，可能是唯一副本。
   - `test.xu-long.com` 432M：含 uploads/媒体，且 MySQL 建库失败。
   - `geoflow` 290M：代码、`.git`、Postgres 数据，可能是唯一副本。
   - `xu-long.com`、`geoseosem.cn`、`wmgeo.cn`、`wmwangzhan.cn`、`agentgeo.cn`：恢复日志有站点，但 MySQL 建库失败；先核查。
3. **低风险、可考虑删除（合计约 150K）**：
   - `test2.xu-long.com` 小目录/单文件、`panel_ssl_site`、`新建文本`、早期 24K `test.xu-long.com` 碎片。
   - 这些即使丢失，影响也很小。
4. **中间项**：
   - `update.xu-long.com` 81M：主题/插件发布包，可能可从源码重新生成；确认后再删。
5. **删除方式**：使用宝塔面板回收站逐项恢复/删除，不要直接 `rm -rf /.Recycle_bin`；先恢复/导出需要的内容，再清空。

## 6. 审计方法

- 只读命令：`find`、`du`、`ls`、`stat`、`grep`（vhost 引用）、读取 `backup_task.json` 与 `restore.log` 元数据。
- 未删除、未恢复、未移动任何文件。
- 未验证：tar.gz 完整性/可解压性、MySQL 数据是否可恢复、每个站点的业务引用。
