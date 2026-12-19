package com.ai4research.user;

import com.ai4research.auth.UserPrincipal;
import com.ai4research.common.PageResponse;
import jakarta.validation.Valid;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/admin/users")
public class AdminUserController {

    private final AdminUserService adminUserService;

    public AdminUserController(AdminUserService adminUserService) {
        this.adminUserService = adminUserService;
    }

    @GetMapping
    @PreAuthorize("hasRole('ADMIN')")
    public PageResponse<AdminDtos.AdminUserView> list(
            @RequestParam(defaultValue = "0") int page,
            @RequestParam(defaultValue = "20") int size,
            @RequestParam(required = false) String query) {
        return adminUserService.list(query, page, size);
    }

    @PatchMapping("/{id}")
    @PreAuthorize("hasRole('ADMIN')")
    public AdminDtos.AdminUserView update(
            @AuthenticationPrincipal UserPrincipal principal,
            @PathVariable Long id,
            @RequestBody AdminDtos.UpdateUserRequest request) {
        return adminUserService.update(principal.id(), id, request);
    }

    @PostMapping("/{id}/reset-password")
    @PreAuthorize("hasRole('ADMIN')")
    public AdminDtos.AdminUserView resetPassword(
            @AuthenticationPrincipal UserPrincipal principal,
            @PathVariable Long id,
            @Valid @RequestBody AdminDtos.ResetPasswordRequest request) {
        return adminUserService.resetPassword(principal.id(), id, request.newPassword());
    }

    @PostMapping("/{id}/reset-quota")
    @PreAuthorize("hasRole('ADMIN')")
    public AdminDtos.AdminUserView resetQuota(
            @AuthenticationPrincipal UserPrincipal principal,
            @PathVariable Long id) {
        return adminUserService.resetQuota(principal.id(), id);
    }
}
