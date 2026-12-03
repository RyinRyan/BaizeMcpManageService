"""Time zone constants shared by the whole process."""
from datetime import timezone, timedelta
TZ_UTC_8 = timezone(timedelta(hours=8))
# Named IANA zone for schedulers; a fixed offset would lose the zone name in logs.
TZ_SHANGHAI = "Asia/Shanghai"
