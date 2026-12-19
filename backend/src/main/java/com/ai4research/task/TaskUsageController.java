package com.ai4research.task;

import com.ai4research.auth.UserPrincipal;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/tasks")
public class TaskUsageController {

    private final ModelUsageService usageService;

    public TaskUsageController(ModelUsageService usageService) {
        this.usageService = usageService;
    }

    @GetMapping("/{id}/usage")
    public TaskDtos.TaskUsageResponse usage(
            @AuthenticationPrincipal UserPrincipal principal,
            @PathVariable String id) {
        return usageService.getUsage(principal.id(), id);
    }
}
