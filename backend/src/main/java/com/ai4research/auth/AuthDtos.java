package com.ai4research.auth;

import com.ai4research.quota.QuotaResponse;
import com.ai4research.user.Role;
import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

import java.time.LocalDateTime;

public final class AuthDtos {

    private AuthDtos() {
    }

    public record RegisterRequest(
            @NotBlank(message = "用户名不能为空")
            @Size(min = 3, max = 32, message = "用户名长度需为 3-32 位")
            @Pattern(
                    regexp = "^[A-Za-z0-9][A-Za-z0-9_.-]{2,31}$",
                    message = "用户名只能包含字母、数字、点、下划线和短横线，且以字母或数字开头")
            String username,
            @NotBlank(message = "密码不能为空")
            @Size(min = 8, max = 72, message = "密码长度需为 8-72 位")
            String password,
            @Size(max = 100, message = "显示名称不能超过 100 个字符")
            String displayName,
            @Email(message = "邮箱格式不正确")
            @Size(max = 255, message = "邮箱不能超过 255 个字符")
            String email
    ) {
    }

    public record LoginRequest(
            @NotBlank(message = "用户名不能为空")
            String username,
            @NotBlank(message = "密码不能为空")
            String password
    ) {
    }

    public record UpdateProfileRequest(
            @Size(max = 100, message = "显示名称不能超过 100 个字符")
            String displayName,
            @Email(message = "邮箱格式不正确")
            @Size(max = 255, message = "邮箱不能超过 255 个字符")
            String email
    ) {
    }

    public record ChangePasswordRequest(
            @NotBlank(message = "当前密码不能为空")
            String currentPassword,
            @NotBlank(message = "新密码不能为空")
            @Size(min = 8, max = 72, message = "新密码长度需为 8-72 位")
            String newPassword
    ) {
    }

    public record EmailRequest(
            @NotBlank(message = "邮箱不能为空")
            @Email(message = "邮箱格式不正确")
            @Size(max = 255, message = "邮箱不能超过 255 个字符")
            String email
    ) {
    }

    public record VerifyEmailRequest(
            @NotBlank(message = "验证令牌不能为空")
            String token
    ) {
    }

    public record ResetPasswordRequest(
            @NotBlank(message = "重置令牌不能为空")
            String token,
            @NotBlank(message = "新密码不能为空")
            @Size(min = 8, max = 72, message = "新密码长度需为 8-72 位")
            String newPassword
    ) {
    }

    public record MessageResponse(
            String message
    ) {
    }

    public record UserView(
            Long id,
            String username,
            String displayName,
            String email,
            boolean emailVerified,
            Role role,
            boolean enabled,
            LocalDateTime createdAt
    ) {
    }

    public record AuthResponse(
            String token,
            UserView user,
            QuotaResponse quota,
            boolean emailVerificationPending
    ) {
    }

    public record MeResponse(
            UserView user,
            QuotaResponse quota
    ) {
    }
}
