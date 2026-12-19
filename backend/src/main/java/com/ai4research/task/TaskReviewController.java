package com.ai4research.task;

import com.ai4research.auth.UserPrincipal;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/tasks")
public class TaskReviewController {

    private final TaskReviewService reviewService;

    public TaskReviewController(TaskReviewService reviewService) {
        this.reviewService = reviewService;
    }

    @GetMapping("/{id}/review")
    public TaskDtos.ReviewResponse review(@AuthenticationPrincipal UserPrincipal principal, @PathVariable String id) {
        return reviewService.getReview(principal.id(), id);
    }
}
