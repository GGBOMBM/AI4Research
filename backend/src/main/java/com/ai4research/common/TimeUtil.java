package com.ai4research.common;

import java.time.LocalDateTime;
import java.time.ZoneId;

public final class TimeUtil {

    public static final ZoneId ZONE = ZoneId.of("Asia/Shanghai");

    private TimeUtil() {
    }

    public static LocalDateTime now() {
        return LocalDateTime.now(ZONE);
    }
}
