package com.ai4research.quota;

import com.ai4research.config.AppProperties;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import java.sql.Date;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.ZoneId;

@Service
public class DailyQuotaService {

    private final JdbcTemplate jdbcTemplate;
    private final AppProperties properties;
    private final ZoneId zone;

    public DailyQuotaService(JdbcTemplate jdbcTemplate, AppProperties properties) {
        this.jdbcTemplate = jdbcTemplate;
        this.properties = properties;
        this.zone = ZoneId.of(properties.getQuota().getZone());
    }

    /**
     * Atomically reserves one task slot for the user's current local day.
     * The row lock plus the insert-if-absent pattern makes concurrent requests safe.
     */
    @Transactional(propagation = Propagation.REQUIRED)
    public boolean tryConsume(long userId) {
        LocalDate today = LocalDate.now(zone);
        Date quotaDate = Date.valueOf(today);
        int limit = dailyLimit();

        jdbcTemplate.update(
                "INSERT IGNORE INTO daily_quota (user_id, quota_date, used_count) VALUES (?, ?, 0)",
                userId, quotaDate);

        Integer used = jdbcTemplate.queryForObject(
                "SELECT used_count FROM daily_quota WHERE user_id = ? AND quota_date = ? FOR UPDATE",
                Integer.class, userId, quotaDate);

        int current = used == null ? 0 : used;
        if (current >= limit) {
            return false;
        }

        jdbcTemplate.update(
                "UPDATE daily_quota SET used_count = used_count + 1 WHERE user_id = ? AND quota_date = ?",
                userId, quotaDate);
        return true;
    }

    /**
     * Resets only the current local day's usage for one user. Past days and
     * the configured daily limit are untouched.
     */
    @Transactional
    public void resetToday(long userId) {
        LocalDate today = LocalDate.now(zone);
        Date quotaDate = Date.valueOf(today);
        jdbcTemplate.update(
                "INSERT IGNORE INTO daily_quota (user_id, quota_date, used_count) VALUES (?, ?, 0)",
                userId, quotaDate);
        jdbcTemplate.update(
                "UPDATE daily_quota SET used_count = 0 WHERE user_id = ? AND quota_date = ?",
                userId, quotaDate);
    }

    public QuotaResponse snapshot(long userId) {
        LocalDate today = LocalDate.now(zone);
        Integer used = jdbcTemplate.query(
                "SELECT used_count FROM daily_quota WHERE user_id = ? AND quota_date = ?",
                rs -> rs.next() ? rs.getInt(1) : 0,
                userId, Date.valueOf(today));
        int current = used == null ? 0 : used;
        int limit = dailyLimit();
        int remaining = Math.max(0, limit - current);
        return new QuotaResponse(limit, current, remaining, today, today.plusDays(1).atStartOfDay());
    }

    public int getUsedToday(long userId) {
        LocalDate today = LocalDate.now(zone);
        Integer used = jdbcTemplate.query(
                "SELECT used_count FROM daily_quota WHERE user_id = ? AND quota_date = ?",
                rs -> rs.next() ? rs.getInt(1) : 0,
                userId, Date.valueOf(today));
        return used == null ? 0 : used;
    }

    public int dailyLimit() {
        return Math.max(1, properties.getQuota().getDailyLimit());
    }

    public LocalDateTime resetTime() {
        return LocalDate.now(zone).plusDays(1).atStartOfDay();
    }
}
