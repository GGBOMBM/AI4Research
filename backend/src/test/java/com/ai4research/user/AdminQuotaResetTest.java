package com.ai4research.user;

import com.ai4research.auth.AccountTokenService;
import com.ai4research.auth.LoginRateLimiter;
import com.ai4research.quota.DailyQuotaService;
import com.ai4research.quota.QuotaResponse;
import org.junit.jupiter.api.Test;
import org.springframework.security.crypto.password.PasswordEncoder;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.Optional;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class AdminQuotaResetTest {

    @Test
    void resetQuotaDelegatesAndReturnsUpdatedQuotaView() {
        UserRepository repository = mock(UserRepository.class);
        DailyQuotaService quotaService = mock(DailyQuotaService.class);
        AdminUserService service = new AdminUserService(
                repository,
                quotaService,
                mock(PasswordEncoder.class),
                mock(LoginRateLimiter.class),
                mock(AccountTokenService.class));

        User target = new User();
        target.setId(7L);
        target.setUsername("target");
        target.setDisplayName("Target User");
        LocalDate today = LocalDate.now();
        when(repository.findById(7L)).thenReturn(Optional.of(target));
        when(quotaService.snapshot(7L))
                .thenReturn(new QuotaResponse(3, 0, 3, today, today.plusDays(1).atStartOfDay()));

        AdminDtos.AdminUserView view = service.resetQuota(1L, 7L);

        verify(quotaService).resetToday(7L);
        assertEquals(0, view.quota().used());
        assertEquals(3, view.quota().remaining());
        assertEquals("target", view.username());
    }
}
