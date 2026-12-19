package com.ai4research.auth;

import com.ai4research.common.ApiException;
import com.ai4research.common.TimeUtil;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.time.Duration;
import java.util.Base64;
import java.util.HexFormat;

@Service
public class AccountTokenService {

    private final SecureRandom secureRandom = new SecureRandom();
    private final AccountTokenRepository tokenRepository;

    public AccountTokenService(AccountTokenRepository tokenRepository) {
        this.tokenRepository = tokenRepository;
    }

    @Transactional
    public String issue(Long userId, AccountTokenPurpose purpose, String targetEmail, Duration ttl) {
        tokenRepository.deleteByUserIdAndPurpose(userId, purpose);
        byte[] random = new byte[32];
        secureRandom.nextBytes(random);
        String raw = Base64.getUrlEncoder().withoutPadding().encodeToString(random);

        AccountToken token = new AccountToken();
        token.setUserId(userId);
        token.setPurpose(purpose);
        token.setTokenHash(hash(raw));
        token.setTargetEmail(targetEmail);
        token.setExpiresAt(TimeUtil.now().plus(ttl));
        tokenRepository.save(token);
        return raw;
    }

    @Transactional
    public void invalidate(Long userId, AccountTokenPurpose purpose) {
        tokenRepository.deleteByUserIdAndPurpose(userId, purpose);
    }

    @Transactional
    public AccountToken consume(String rawToken, AccountTokenPurpose purpose) {
        if (rawToken == null || rawToken.isBlank()) {
            throw invalidToken();
        }
        AccountToken token = tokenRepository.findByTokenHashAndPurpose(hash(rawToken.trim()), purpose)
                .orElseThrow(this::invalidToken);
        if (token.getUsedAt() != null || !token.getExpiresAt().isAfter(TimeUtil.now())) {
            throw invalidToken();
        }
        token.setUsedAt(TimeUtil.now());
        tokenRepository.save(token);
        return token;
    }

    private ApiException invalidToken() {
        return new ApiException(HttpStatus.BAD_REQUEST, "INVALID_ACCOUNT_TOKEN", "链接无效或已过期，请重新获取");
    }

    private String hash(String raw) {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            return HexFormat.of().formatHex(digest.digest(raw.getBytes(StandardCharsets.UTF_8)));
        } catch (Exception ex) {
            throw new IllegalStateException("Could not hash account token", ex);
        }
    }
}
