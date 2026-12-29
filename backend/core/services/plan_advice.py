from __future__ import annotations

import os

CATEGORY_LABELS = {
    "logs": "日志文件",
    "archives": "压缩归档",
    "data": "数据文件",
    "binary": "二进制/程序文件",
    "other": "其他文件",
}

RISK_LABELS = {"low": "低风险", "medium": "中风险", "high": "高风险"}

RULE_ADVICE = {
    "www-logs-old": (
        "旧站点日志 / WAF 日志（/www/wwwlogs）",
        (
            "清理 /www/wwwlogs 下 30 天未更新的站点访问/错误日志、宝塔免费 WAF 日志"
            "和历史日志压缩备份，每组保留最新 5 个；清理前请按页面“文件类型与用途”逐类确认。"
        ),
    ),
    "apt-rotated-logs": (
        "APT 轮转日志（/var/log/apt）",
        "APT 历史轮转日志，已保留最新 2 个；清理较早的压缩轮转日志不影响软件包数据库与系统运行。",
    ),
    "unattended-upgrades-logs": (
        "自动更新日志（/var/log/unattended-upgrades）",
        "无人值守安全更新历史日志，已保留最新 2 个；清理旧轮转文件影响很小。",
    ),
    "letsencrypt-rotated-logs": (
        "Let's Encrypt 日志（/var/log/letsencrypt）",
        "证书申请/续期日志，不包含证书私钥；保留最新 2 个，清理旧轮转日志不影响证书续期。",
    ),
    "oneav-rotated-logs": (
        "OneAV 轮转日志（/var/log/oneav）",
        (
            "OneAV 代理的压缩轮转日志，已保留最新 2 个；"
            "代理仍在运行，清理旧轮转文件前可结合安全审计需求确认。"
        ),
    ),
    "oneav-legacy-logs": (
        "OneAV 卸载残留日志（/var/log/oneav）",
        "OneAV 已卸载，以下为残留的运行/安装/告警日志，不再有服务写入；建议清理释放空间。",
    ),
    "sssd-rotated-logs": (
        "SSSD 轮转日志（/var/log/sssd）",
        "系统身份认证缓存服务的轮转日志，文件很小；保留最新 2 个，清理旧文件影响极低。",
    ),
    "rotated-logs": (
        "旧轮转日志（/var/log/apt）",
        "按规则筛选出的旧压缩轮转日志，保留最新 2 个；清理不影响当前服务运行。",
    ),
}


def guide_for_item(item: dict) -> dict:
    path = str(item.get("path") or "")
    rule_id = str(item.get("rule_id") or "")
    name = os.path.basename(path)
    lower = name.lower()

    if path.startswith("/var/log/apt/"):
        return {
            "type": "APT 轮转日志（压缩）",
            "description": (
                "APT 软件包管理器的历史轮转日志，记录安装/升级/卸载操作；"
                "不是当前软件包数据库。"
            ),
            "advice": "可清理。规则已保留最新 2 个，清理较早轮转日志不影响系统运行。",
            "tone": "safe",
        }
    if path.startswith("/var/log/unattended-upgrades/"):
        return {
            "type": "自动安全更新日志（压缩）",
            "description": "Ubuntu 无人值守自动安全更新的历史轮转日志，仅记录更新过程。",
            "advice": "可清理。已保留最新 2 个，旧记录不影响更新机制。",
            "tone": "safe",
        }
    if path.startswith("/var/log/letsencrypt/"):
        return {
            "type": "Let's Encrypt 日志（压缩）",
            "description": "证书申请/续期调试日志，不包含证书或私钥；证书本身在 /etc/letsencrypt。",
            "advice": "可清理。旧轮转日志不影响证书续期与 HTTPS 服务。",
            "tone": "safe",
        }
    if path.startswith("/www/wwwlogs/free_waf_log/"):
        return {
            "type": "宝塔免费 WAF 日志",
            "description": (
                "宝塔免费 WAF（Web 应用防火墙）按站点每日生成的访问/拦截日志，"
                "已超过 30 天未更新；不是网站程序文件或数据库数据。"
            ),
            "advice": (
                "通常可清理；如正在排查攻击、封禁记录或需要安全审计，请先确认是否保留。"
                "规则已保留最新日志。"
            ),
            "tone": "caution",
        }
    if path.startswith("/www/wwwlogs/history_backups/"):
        return {
            "type": "站点历史日志备份（压缩）",
            "description": (
                "宝塔面板自动归档的旧站点访问日志压缩备份，位于 "
                "/www/wwwlogs/history_backups；不是网站数据或数据库备份。"
            ),
            "advice": (
                "可清理；归档后不便回查历史访问记录，确认不再需要审计后再处理。"
                "规则已保留最新 5 个备份。"
            ),
            "tone": "caution",
        }
    if path.startswith("/www/wwwlogs/"):
        is_error = "error" in lower
        return {
            "type": "Nginx 站点错误日志" if is_error else "Nginx 站点访问日志",
            "description": (
                "宝塔 Nginx 站点的错误日志，已超过 30 天未更新；"
                if is_error
                else "宝塔 Nginx 站点的访问日志，已超过 30 天未更新；"
            )
            + "通常属于已下线或已停止写入的旧站点日志。",
            "advice": (
                "可清理，但请先确认对应站点已下线且不再需要排障/审计记录；"
                "规则已保留最新 5 个。"
            ),
            "tone": "caution",
        }
    if path.startswith("/var/log/oneav/"):
        if rule_id == "oneav-legacy-logs":
            return {
                "type": "OneAV 卸载残留日志",
                "description": (
                    "OneAV（ThreatBook）代理已从本机卸载，这些是残留的运行/安装/告警日志，"
                    "不再被服务写入。"
                ),
                "advice": "建议清理。不影响系统或 OneAV 服务（已卸载）。",
                "tone": "safe",
            }
        return {
            "type": "OneAV 安全代理轮转日志",
            "description": "OneAV 威胁检测代理的旧压缩日志；代理仍在运行，当前日志文件不在候选中。",
            "advice": "可清理。已保留最新 2 个；如有安全事件审计需求，建议保留更多或暂不清理。",
            "tone": "caution",
        }
    if path.startswith("/var/log/sssd/"):
        return {
            "type": "SSSD 轮转日志",
            "description": "系统身份认证缓存服务（sssd）的轮转日志，体积很小。",
            "advice": "可清理，影响极低。",
            "tone": "safe",
        }

    category = str(item.get("category") or "other")
    if lower.endswith(".gz") or ".gz." in lower or lower.endswith(".xz"):
        return {
            "type": CATEGORY_LABELS["archives"],
            "description": "压缩归档文件，可能包含旧日志、备份或导出数据。",
            "advice": "请先确认文件来源以及是否仍需恢复/审计，不建议盲目删除。",
            "tone": "caution",
        }
    if lower.endswith(".log") or ".log." in lower:
        return {
            "type": CATEGORY_LABELS["logs"],
            "description": "文本日志文件，来源需要结合所在目录判断。",
            "advice": "请确认所属服务以及是否仍需排障/审计后再决定。",
            "tone": "caution",
        }
    return {
        "type": CATEGORY_LABELS.get(category, CATEGORY_LABELS["other"]),
        "description": "未识别的文件类型，系统已按规则筛出，但需要人工确认用途。",
        "advice": "谨慎处理；建议先查看文件内容或询问服务负责人。",
        "tone": "caution",
    }


def build_plan_guidance(plan) -> dict:
    overall = [
        (
            "这是只读 Dry-run 计划：当前版本没有删除执行器，"
            "人工确认只会记录审核结果，不会删除任何文件。"
        ),
        (
            "候选按固定规则筛选，并经过路径保护校验；"
            "数据库、配置、证书、SSH、宝塔运行环境、备份与回收站等不会进入候选。"
        ),
    ]
    stats: dict[str, dict[str, int]] = {}
    for item in plan.items:
        if not isinstance(item, dict):
            continue
        rule_id = str(item.get("rule_id") or "unknown")
        bucket = stats.setdefault(rule_id, {"count": 0, "bytes": 0})
        bucket["count"] += 1
        try:
            bucket["bytes"] += int(item.get("size") or 0)
        except (TypeError, ValueError):
            pass
    rules = []
    for rule_id, bucket in sorted(stats.items(), key=lambda pair: pair[1]["bytes"], reverse=True):
        label, advice = RULE_ADVICE.get(
            rule_id, (rule_id, "请根据文件路径与用途逐项确认后再决定。")
        )
        rules.append(
            {
                "rule_id": rule_id,
                "label": label,
                "advice": advice,
                "count": bucket["count"],
                "bytes": bucket["bytes"],
            }
        )
    return {"overall": overall, "rules": rules}
