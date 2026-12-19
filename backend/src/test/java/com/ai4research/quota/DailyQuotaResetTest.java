package com.ai4research.quota;

import com.ai4research.config.AppProperties;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.jdbc.core.JdbcTemplate;

import java.sql.Date;
import java.util.List;

import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;

class DailyQuotaResetTest {

    @Test
    void resetTodayCreatesAndZeroesOnlyTheCurrentQuotaRow() {
        JdbcTemplate jdbcTemplate = mock(JdbcTemplate.class);
        DailyQuotaService service = new DailyQuotaService(jdbcTemplate, new AppProperties());

        service.resetToday(17L);

        ArgumentCaptor<String> sql = ArgumentCaptor.forClass(String.class);
        verify(jdbcTemplate, times(2)).update(sql.capture(), eq(17L), any(Date.class));
        List<String> statements = sql.getAllValues();
        assertTrue(statements.stream().anyMatch(value -> value.contains("INSERT IGNORE INTO daily_quota")));
        assertTrue(statements.stream().anyMatch(value -> value.contains("SET used_count = 0")));
    }
}
