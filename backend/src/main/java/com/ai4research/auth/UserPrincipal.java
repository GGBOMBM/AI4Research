package com.ai4research.auth;

import com.ai4research.user.Role;

public record UserPrincipal(Long id, String username, Role role) {
}
