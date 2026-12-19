package com.ai4research.user;

import com.ai4research.auth.AccountTokenPurpose;
import com.ai4research.auth.AccountTokenService;
import com.ai4research.auth.LoginRateLimiter;
import com.ai4research.common.ApiException;
import com.ai4research.common.PageResponse;
import com.ai4research.quota.DailyQuotaService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.http.HttpStatus;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;

@Service
public class AdminUserService {

    private static final Logger log = LoggerFactory.getLogger(AdminUserService.class);

    private final UserRepository userRepository;
    private final DailyQuotaService quotaService;
    private final PasswordEncoder passwordEncoder;
    private final LoginRateLimiter loginRateLimiter;
    private final AccountTokenService accountTokenService;

    public AdminUserService(UserRepository userRepository,
                            DailyQuotaService quotaService,
                            PasswordEncoder passwordEncoder,
                            LoginRateLimiter loginRateLimiter,
                            AccountTokenService accountTokenService) {
        this.userRepository = userRepository;
        this.quotaService = quotaService;
        this.passwordEncoder = passwordEncoder;
        this.loginRateLimiter = loginRateLimiter;
        this.accountTokenService = accountTokenService;
    }

    @Transactional(readOnly = true)
    public PageResponse<AdminDtos.AdminUserView> list(String query, int page, int size) {
        int safePage = Math.max(0, page);
        int safeSize = Math.min(100, Math.max(1, size));
        PageRequest pageRequest = PageRequest.of(safePage, safeSize, Sort.by(Sort.Direction.ASC, "id"));
        String normalized = query == null ? "" : query.trim();
        Page<User> result = normalized.isEmpty()
                ? userRepository.findAll(pageRequest)
                : userRepository.search(normalized, pageRequest);
        List<AdminDtos.AdminUserView> items = result.getContent().stream()
                .map(this::toView)
                .toList();
        return new PageResponse<>(items, result.getNumber(), result.getSize(), result.getTotalElements());
    }

    @Transactional
    public AdminDtos.AdminUserView update(Long actorId, Long targetId, AdminDtos.UpdateUserRequest request) {
        User target = userRepository.findById(targetId)
                .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "USER_NOT_FOUND", "用户不存在"));

        boolean changed = false;

        if (request.enabled() != null && request.enabled() != target.isEnabled()) {
            if (!request.enabled() && targetId.equals(actorId)) {
                throw new ApiException(HttpStatus.BAD_REQUEST, "CANNOT_DISABLE_SELF", "不能禁用自己的账号");
            }
            target.setEnabled(request.enabled());
            target.setTokenVersion(target.getTokenVersion() + 1);
            changed = true;
        }

        if (request.role() != null && request.role() != target.getRole()) {
            if (targetId.equals(actorId)) {
                throw new ApiException(HttpStatus.BAD_REQUEST, "CANNOT_CHANGE_OWN_ROLE", "不能修改自己的角色");
            }
            target.setRole(request.role());
            target.setTokenVersion(target.getTokenVersion() + 1);
            changed = true;
        }

        if (changed) {
            userRepository.saveAndFlush(target);
        }
        return toView(target);
    }

    @Transactional
    public AdminDtos.AdminUserView resetPassword(Long actorId, Long targetId, String newPassword) {
        User target = userRepository.findById(targetId)
                .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "USER_NOT_FOUND", "用户不存在"));
        if (targetId.equals(actorId)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "CANNOT_RESET_SELF", "请在账号设置中修改自己的密码");
        }
        if (passwordEncoder.matches(newPassword, target.getPasswordHash())) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "PASSWORD_UNCHANGED", "新密码不能与当前密码相同");
        }
        target.setPasswordHash(passwordEncoder.encode(newPassword));
        target.setTokenVersion(target.getTokenVersion() + 1);
        userRepository.saveAndFlush(target);
        accountTokenService.invalidate(targetId, AccountTokenPurpose.PASSWORD_RESET);
        loginRateLimiter.reset(target.getUsername());
        return toView(target);
    }

    @Transactional
    public AdminDtos.AdminUserView resetQuota(Long actorId, Long targetId) {
        User target = userRepository.findById(targetId)
                .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "USER_NOT_FOUND", "用户不存在"));
        quotaService.resetToday(targetId);
        log.info("Admin {} reset daily quota for user {}", actorId, targetId);
        return toView(target);
    }

    private AdminDtos.AdminUserView toView(User user) {
        return new AdminDtos.AdminUserView(
                user.getId(),
                user.getUsername(),
                user.getDisplayName(),
                user.getEmail(),
                user.isEmailVerified(),
                user.getRole(),
                user.isEnabled(),
                user.getCreatedAt(),
                quotaService.snapshot(user.getId()));
    }
}
