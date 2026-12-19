package com.ai4research.user;

import com.ai4research.quota.QuotaResponse;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

import java.time.LocalDateTime;

public final class AdminDtos {

    private AdminDtos() {
    }

    public record AdminUserView(
            Long id,
            String username,
            String displayName,
            String email,
            boolean emailVerified,
            Role role,
            boolean enabled,
            LocalDateTime createdAt,
            QuotaResponse quota
    ) {
    }

    public record UpdateUserRequest(
            Boolean enabled,
            Role role
    ) {
    }

    public record ResetPasswordRequest(
            @NotBlank(message = "新密码不能为空")
            @Size(min = 8, max = 72, message = "新密码长度需为 8-72 位")
            String newPassword
    ) {
    }
}
