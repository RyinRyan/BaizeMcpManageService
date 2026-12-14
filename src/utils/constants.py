"""Time zone constants shared by the whole process."""

from datetime import timedelta, timezone

TZ_UTC_8 = timezone(timedelta(hours=8))
# Named IANA zone for schedulers; a fixed offset would lose the zone name in logs.
TZ_SHANGHAI = "Asia/Shanghai"

HTTP_KEEP_ALIVE_SECONDS = 30
