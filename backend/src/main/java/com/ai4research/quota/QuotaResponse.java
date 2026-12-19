package com.ai4research.quota;

import java.time.LocalDate;
import java.time.LocalDateTime;

public record QuotaResponse(
        int limit,
        int used,
        int remaining,
        LocalDate date,
        LocalDateTime resetsAt
) {
}
