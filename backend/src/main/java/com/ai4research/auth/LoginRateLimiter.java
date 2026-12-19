package com.ai4research.auth;

import com.ai4research.common.ApiException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataAccessException;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;

import java.time.Duration;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.TimeUnit;

@Component
public class LoginRateLimiter {

    private static final Logger log = LoggerFactory.getLogger(LoginRateLimiter.class);
    private static final int MAX_ATTEMPTS = 5;
    private static final Duration WINDOW = Duration.ofMinutes(15);
    private static final String PREFIX = "ai4r:auth:login:fail:";

    private final StringRedisTemplate redisTemplate;

    public LoginRateLimiter(StringRedisTemplate redisTemplate) {
        this.redisTemplate = redisTemplate;
    }

    public void assertAllowed(String username) {
        String key = key(username);
        try {
            String value = redisTemplate.opsForValue().get(key);
            if (value == null) {
                return;
            }
            int attempts = Integer.parseInt(value);
            if (attempts >= MAX_ATTEMPTS) {
                Long ttl = redisTemplate.getExpire(key, TimeUnit.SECONDS);
                Map<String, Object> details = Map.of(
                        "retry_after_seconds", ttl == null || ttl < 0 ? WINDOW.toSeconds() : ttl);
                throw new ApiException(
                        HttpStatus.TOO_MANY_REQUESTS,
                        "TOO_MANY_LOGIN_ATTEMPTS",
                        "登录失败次数过多，请稍后再试",
                        details);
            }
        } catch (DataAccessException | NumberFormatException ex) {
            log.warn("Login rate limiter unavailable for username={}, allowing attempt: {}", username, ex.getClass().getSimpleName());
        }
    }

    public void recordFailure(String username) {
        String key = key(username);
        try {
            Long count = redisTemplate.opsForValue().increment(key);
            if (count != null && count == 1L) {
                redisTemplate.expire(key, WINDOW);
            }
        } catch (DataAccessException ex) {
            log.warn("Could not record login failure: {}", ex.getClass().getSimpleName());
        }
    }

    public void reset(String username) {
        try {
            redisTemplate.delete(key(username));
        } catch (DataAccessException ex) {
            log.warn("Could not reset login rate limiter: {}", ex.getClass().getSimpleName());
        }
    }

    private String key(String username) {
        return PREFIX + username.trim().toLowerCase(Locale.ROOT);
    }
}
