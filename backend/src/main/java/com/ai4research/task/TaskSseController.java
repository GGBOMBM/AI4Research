package com.ai4research.task;

import com.ai4research.auth.UserPrincipal;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.http.MediaType;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

@RestController
@RequestMapping("/api/tasks")
public class TaskSseController {

    private final TaskSseService sseService;

    public TaskSseController(TaskSseService sseService) {
        this.sseService = sseService;
    }

    @GetMapping(value = "/{id}/events", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public SseEmitter events(@AuthenticationPrincipal UserPrincipal principal,
                             @PathVariable String id,
                             @RequestHeader(value = "Last-Event-ID", required = false) String lastEventIdHeader,
                             HttpServletResponse response) {
        long lastEventId = 0L;
        if (lastEventIdHeader != null && !lastEventIdHeader.isBlank()) {
            try {
                lastEventId = Math.max(0L, Long.parseLong(lastEventIdHeader.trim()));
            } catch (NumberFormatException ignored) {
                lastEventId = 0L;
            }
        }
        response.setHeader("Cache-Control", "no-cache, no-transform");
        response.setHeader("X-Accel-Buffering", "no");
        return sseService.connect(id, principal.id(), lastEventId);
    }
}
