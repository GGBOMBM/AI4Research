package com.ai4research.auth;

import com.ai4research.common.ApiException;
import com.ai4research.common.TimeUtil;
import com.ai4research.config.AppProperties;
import com.ai4research.project.Project;
import com.ai4research.project.ProjectRepository;
import com.ai4research.quota.DailyQuotaService;
import com.ai4research.user.Role;
import com.ai4research.user.User;
import com.ai4research.user.UserRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Duration;
import java.util.Locale;
import java.util.Objects;
import java.util.UUID;

@Service
public class AuthService {

    private static final Logger log = LoggerFactory.getLogger(AuthService.class);

    private final UserRepository userRepository;
    private final ProjectRepository projectRepository;
    private final PasswordEncoder passwordEncoder;
    private final JwtService jwtService;
    private final DailyQuotaService quotaService;
    private final LoginRateLimiter loginRateLimiter;
    private final AppProperties properties;
    private final AccountTokenService accountTokenService;
    private final EmailService emailService;

    public AuthService(UserRepository userRepository,
                       ProjectRepository projectRepository,
                       PasswordEncoder passwordEncoder,
                       JwtService jwtService,
                       DailyQuotaService quotaService,
                       LoginRateLimiter loginRateLimiter,
                       AppProperties properties,
                       AccountTokenService accountTokenService,
                       EmailService emailService) {
        this.userRepository = userRepository;
        this.projectRepository = projectRepository;
        this.passwordEncoder = passwordEncoder;
        this.jwtService = jwtService;
        this.quotaService = quotaService;
        this.loginRateLimiter = loginRateLimiter;
        this.properties = properties;
        this.accountTokenService = accountTokenService;
        this.emailService = emailService;
    }

    @Transactional
    public AuthDtos.AuthResponse register(AuthDtos.RegisterRequest request) {
        if (!properties.getRegistration().isEnabled()) {
            throw new ApiException(HttpStatus.FORBIDDEN, "REGISTRATION_DISABLED", "当前暂未开放注册");
        }
        String username = request.username().trim();
        if (userRepository.existsByUsernameIgnoreCase(username)) {
            throw new ApiException(HttpStatus.CONFLICT, "USERNAME_TAKEN", "用户名已被使用");
        }
        String email = normalizeEmail(request.email());
        boolean verificationRequired = properties.getRegistration().isEmailVerificationRequired();
        if (verificationRequired && email == null) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "EMAIL_REQUIRED", "当前需要邮箱才能注册");
        }
        if (email != null && userRepository.existsByEmailIgnoreCase(email)) {
            throw new ApiException(HttpStatus.CONFLICT, "EMAIL_TAKEN", "邮箱已被使用");
        }
        if (verificationRequired && !emailService.isAvailable()) {
            throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "MAIL_UNAVAILABLE", "邮件服务暂不可用，请联系管理员");
        }

        User user = new User();
        user.setUsername(username);
        user.setPasswordHash(passwordEncoder.encode(request.password()));
        user.setDisplayName(normalizeDisplayName(request.displayName(), username));
        user.setEmail(email);
        user.setEmailVerified(false);
        user.setRole(Role.USER);
        user.setEnabled(true);
        user.setTokenVersion(0);
        userRepository.saveAndFlush(user);

        createDefaultProject(user);
        loginRateLimiter.reset(username);

        if (email != null && emailService.isAvailable()) {
            if (verificationRequired) {
                issueAndSendVerification(user);
            } else {
                try {
                    issueAndSendVerification(user);
                } catch (RuntimeException ex) {
                    log.warn("Verification email could not be sent for user {}", user.getId());
                }
            }
        }

        boolean pending = emailVerificationPending(user);
        String token = verificationRequired && pending ? null : jwtService.generateToken(user);
        return new AuthDtos.AuthResponse(
                token,
                toView(user),
                quotaService.snapshot(user.getId()),
                pending);
    }

    @Transactional
    public AuthDtos.AuthResponse login(AuthDtos.LoginRequest request) {
        String username = request.username().trim();
        loginRateLimiter.assertAllowed(username);

        User user = userRepository.findByUsernameIgnoreCase(username).orElse(null);
        if (user == null || !passwordEncoder.matches(request.password(), user.getPasswordHash())) {
            loginRateLimiter.recordFailure(username);
            throw new ApiException(HttpStatus.UNAUTHORIZED, "INVALID_CREDENTIALS", "用户名或密码错误");
        }
        if (!user.isEnabled()) {
            throw new ApiException(HttpStatus.FORBIDDEN, "ACCOUNT_DISABLED", "账号已被禁用，请联系管理员");
        }
        if (properties.getRegistration().isEmailVerificationRequired()
                && user.getRole() != Role.ADMIN
                && !user.isEmailVerified()) {
            throw new ApiException(HttpStatus.FORBIDDEN, "EMAIL_NOT_VERIFIED", "请先完成邮箱验证，再登录");
        }

        user.setLastLoginAt(TimeUtil.now());
        userRepository.save(user);
        loginRateLimiter.reset(username);

        return new AuthDtos.AuthResponse(
                jwtService.generateToken(user),
                toView(user),
                quotaService.snapshot(user.getId()),
                emailVerificationPending(user));
    }

    @Transactional(readOnly = true)
    public AuthDtos.MeResponse me(Long userId) {
        User user = requiredUser(userId);
        return new AuthDtos.MeResponse(toView(user), quotaService.snapshot(userId));
    }

    @Transactional
    public AuthDtos.MeResponse updateProfile(Long userId, AuthDtos.UpdateProfileRequest request) {
        User user = requiredUser(userId);
        if (request.displayName() != null) {
            user.setDisplayName(normalizeDisplayName(request.displayName(), user.getUsername()));
        }
        if (request.email() != null) {
            String newEmail = normalizeEmail(request.email());
            String oldEmail = normalizeEmail(user.getEmail());
            if (!Objects.equals(oldEmail, newEmail)) {
                if (properties.getRegistration().isEmailVerificationRequired() && newEmail == null) {
                    throw new ApiException(HttpStatus.BAD_REQUEST, "EMAIL_REQUIRED", "当前账号需要绑定邮箱");
                }
                if (newEmail != null) {
                    User other = userRepository.findByEmailIgnoreCase(newEmail).orElse(null);
                    if (other != null && !other.getId().equals(userId)) {
                        throw new ApiException(HttpStatus.CONFLICT, "EMAIL_TAKEN", "邮箱已被使用");
                    }
                }
                user.setEmail(newEmail);
                user.setEmailVerified(false);
                userRepository.save(user);
                if (newEmail == null) {
                    accountTokenService.invalidate(userId, AccountTokenPurpose.EMAIL_VERIFICATION);
                } else if (emailService.isAvailable()) {
                    if (properties.getRegistration().isEmailVerificationRequired()) {
                        issueAndSendVerification(user);
                    } else {
                        try {
                            issueAndSendVerification(user);
                        } catch (RuntimeException ex) {
                            log.warn("Verification email could not be sent for user {}", user.getId());
                        }
                    }
                }
            }
        }
        userRepository.save(user);
        return new AuthDtos.MeResponse(toView(user), quotaService.snapshot(userId));
    }

    @Transactional
    public AuthDtos.AuthResponse changePassword(Long userId, AuthDtos.ChangePasswordRequest request) {
        User user = requiredUser(userId);
        if (!passwordEncoder.matches(request.currentPassword(), user.getPasswordHash())) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_CURRENT_PASSWORD", "当前密码不正确");
        }
        if (passwordEncoder.matches(request.newPassword(), user.getPasswordHash())) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "PASSWORD_UNCHANGED", "新密码不能与当前密码相同");
        }
        user.setPasswordHash(passwordEncoder.encode(request.newPassword()));
        user.setTokenVersion(user.getTokenVersion() + 1);
        userRepository.save(user);
        accountTokenService.invalidate(userId, AccountTokenPurpose.PASSWORD_RESET);
        loginRateLimiter.reset(user.getUsername());
        return new AuthDtos.AuthResponse(
                jwtService.generateToken(user),
                toView(user),
                quotaService.snapshot(userId),
                emailVerificationPending(user));
    }

    @Transactional
    public AuthDtos.MessageResponse verifyEmail(String rawToken) {
        AccountToken token = accountTokenService.consume(rawToken, AccountTokenPurpose.EMAIL_VERIFICATION);
        User user = requiredUser(token.getUserId());
        if (user.getEmail() == null
                || token.getTargetEmail() == null
                || !user.getEmail().equalsIgnoreCase(token.getTargetEmail())) {
            throw invalidAccountToken();
        }
        user.setEmailVerified(true);
        userRepository.save(user);
        return new AuthDtos.MessageResponse("邮箱验证成功");
    }

    @Transactional
    public AuthDtos.MessageResponse resendVerification(AuthDtos.EmailRequest request) {
        if (!emailService.isAvailable()) {
            throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "MAIL_UNAVAILABLE", "邮件服务暂不可用，请联系管理员");
        }
        String email = normalizeEmail(request.email());
        User user = email == null ? null : userRepository.findByEmailIgnoreCase(email).orElse(null);
        if (user != null && user.getEmail() != null && !user.isEmailVerified()) {
            issueAndSendVerification(user);
        }
        return new AuthDtos.MessageResponse("如果该邮箱存在未验证账号，验证邮件已发送");
    }

    @Transactional
    public AuthDtos.MessageResponse forgotPassword(AuthDtos.EmailRequest request) {
        if (!emailService.isAvailable()) {
            throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "MAIL_UNAVAILABLE", "邮件服务暂不可用，请联系管理员");
        }
        String email = normalizeEmail(request.email());
        User user = email == null ? null : userRepository.findByEmailIgnoreCase(email).orElse(null);
        if (user != null && user.getEmail() != null) {
            String token = accountTokenService.issue(
                    user.getId(),
                    AccountTokenPurpose.PASSWORD_RESET,
                    user.getEmail(),
                    Duration.ofMinutes(Math.max(1, properties.getMail().getResetTtlMinutes())));
            emailService.sendPasswordReset(user, token);
        }
        return new AuthDtos.MessageResponse("如果该邮箱已注册，重置密码邮件将发送到该邮箱");
    }

    @Transactional
    public AuthDtos.MessageResponse resetPassword(AuthDtos.ResetPasswordRequest request) {
        AccountToken token = accountTokenService.consume(request.token(), AccountTokenPurpose.PASSWORD_RESET);
        User user = requiredUser(token.getUserId());
        if (user.getEmail() == null
                || token.getTargetEmail() == null
                || !user.getEmail().equalsIgnoreCase(token.getTargetEmail())) {
            throw invalidAccountToken();
        }
        if (passwordEncoder.matches(request.newPassword(), user.getPasswordHash())) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "PASSWORD_UNCHANGED", "新密码不能与当前密码相同");
        }
        user.setPasswordHash(passwordEncoder.encode(request.newPassword()));
        user.setTokenVersion(user.getTokenVersion() + 1);
        user.setEmailVerified(true);
        userRepository.save(user);
        loginRateLimiter.reset(user.getUsername());
        return new AuthDtos.MessageResponse("密码已重置，请使用新密码登录");
    }

    private User requiredUser(Long userId) {
        return userRepository.findById(userId)
                .orElseThrow(() -> new ApiException(HttpStatus.UNAUTHORIZED, "USER_NOT_FOUND", "用户不存在"));
    }

    private void issueAndSendVerification(User user) {
        String token = accountTokenService.issue(
                user.getId(),
                AccountTokenPurpose.EMAIL_VERIFICATION,
                user.getEmail(),
                Duration.ofHours(Math.max(1, properties.getMail().getVerificationTtlHours())));
        emailService.sendVerification(user, token);
    }

    private boolean emailVerificationPending(User user) {
        return user.getEmail() != null && !user.isEmailVerified();
    }

    private ApiException invalidAccountToken() {
        return new ApiException(HttpStatus.BAD_REQUEST, "INVALID_ACCOUNT_TOKEN", "链接无效或已过期，请重新获取");
    }

    private void createDefaultProject(User user) {
        Project project = new Project(
                UUID.randomUUID().toString(),
                user.getId(),
                "默认研究项目",
                "系统自动创建的默认研究项目");
        projectRepository.save(project);
    }

    private String normalizeDisplayName(String displayName, String username) {
        if (displayName == null || displayName.isBlank()) {
            return username;
        }
        return displayName.trim();
    }

    private String normalizeEmail(String email) {
        if (email == null || email.isBlank()) {
            return null;
        }
        return email.trim().toLowerCase(Locale.ROOT);
    }

    private AuthDtos.UserView toView(User user) {
        return new AuthDtos.UserView(
                user.getId(),
                user.getUsername(),
                user.getDisplayName(),
                user.getEmail(),
                user.isEmailVerified(),
                user.getRole(),
                user.isEnabled(),
                user.getCreatedAt());
    }
}
