package com.ai4research.quota;

import com.ai4research.auth.UserPrincipal;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/quota")
public class QuotaController {

    private final DailyQuotaService quotaService;

    public QuotaController(DailyQuotaService quotaService) {
        this.quotaService = quotaService;
    }

    @GetMapping
    public QuotaResponse current(@AuthenticationPrincipal UserPrincipal principal) {
        return quotaService.snapshot(principal.id());
    }
}
