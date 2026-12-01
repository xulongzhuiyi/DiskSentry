from __future__ import annotations

from disksentry.anomaly import Thresholds

from ..models import ThresholdSetting


def get_thresholds(server) -> Thresholds:
    try:
        value = server.thresholds
    except ThresholdSetting.DoesNotExist:
        return Thresholds()
    return Thresholds(
        disk_warn_pct=value.disk_warn_pct,
        disk_critical_pct=value.disk_critical_pct,
        dir_growth_min_bytes=value.dir_growth_min_bytes,
        dir_growth_pct=value.dir_growth_pct,
        new_dir_min_bytes=value.new_dir_min_bytes,
        log_growth_min_bytes=value.log_growth_min_bytes,
    )
