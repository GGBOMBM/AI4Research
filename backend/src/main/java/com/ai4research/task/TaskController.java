package com.ai4research.task;

import com.ai4research.auth.UserPrincipal;
import com.ai4research.common.PageResponse;
import com.ai4research.common.ApiException;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/tasks")
public class TaskController {

    private final TaskService taskService;
    private final AgentOrchestrator orchestrator;
    private final TaskQueueService taskQueue;

    public TaskController(TaskService taskService,
                          AgentOrchestrator orchestrator,
                          TaskQueueService taskQueue) {
        this.taskService = taskService;
        this.orchestrator = orchestrator;
        this.taskQueue = taskQueue;
    }

    @PostMapping
    public ResponseEntity<TaskDtos.CreateTaskResponse> create(
            @AuthenticationPrincipal UserPrincipal principal,
            @RequestHeader(value = "Idempotency-Key", required = false) String idempotencyKey,
            @Valid @RequestBody TaskDtos.CreateTaskRequest request) {
        TaskCreationOutcome outcome = taskService.createTask(principal.id(), request, idempotencyKey);
        if (outcome.created()) {
            String taskId = outcome.response().task().id();
            if (!taskQueue.enqueue(taskId)) {
                orchestrator.startAsync(taskId);
            }
        }
        return ResponseEntity.status(HttpStatus.CREATED).body(outcome.response());
    }

    @GetMapping
    public PageResponse<TaskDtos.TaskView> list(
            @AuthenticationPrincipal UserPrincipal principal,
            @RequestParam(defaultValue = "0") int page,
            @RequestParam(defaultValue = "20") int size) {
        return taskService.listTasks(principal.id(), page, size);
    }

    @GetMapping("/{id}")
    public TaskDtos.TaskView get(@AuthenticationPrincipal UserPrincipal principal, @PathVariable String id) {
        return taskService.getTaskView(principal.id(), id);
    }

    @PostMapping("/{id}/rerun")
    public ResponseEntity<TaskDtos.CreateTaskResponse> rerun(
            @AuthenticationPrincipal UserPrincipal principal,
            @PathVariable String id,
            @RequestHeader(value = "Idempotency-Key", required = false) String idempotencyKey) {
        TaskCreationOutcome outcome = taskService.rerunCancelledTask(
                principal.id(), id, idempotencyKey);
        if (outcome.created()) {
            String newTaskId = outcome.response().task().id();
            if (!taskQueue.enqueue(newTaskId)) {
                orchestrator.startAsync(newTaskId);
            }
        }
        return ResponseEntity.status(HttpStatus.CREATED).body(outcome.response());
    }

    @PostMapping("/{id}/confirm")
    public TaskDtos.TaskView confirmOutline(
            @AuthenticationPrincipal UserPrincipal principal,
            @PathVariable String id,
            @Valid @RequestBody TaskDtos.ConfirmOutlineRequest request) {
        taskService.getOwnedTask(principal.id(), id);
        orchestrator.confirmOutlineAsync(id, request.outline());
        return taskService.getTaskView(principal.id(), id);
    }

    @PostMapping("/{id}/retry")
    public TaskDtos.TaskView retry(
            @AuthenticationPrincipal UserPrincipal principal,
            @PathVariable String id) {
        taskService.getOwnedTask(principal.id(), id);
        orchestrator.retryFailedTask(id);
        return taskService.getTaskView(principal.id(), id);
    }

    @PostMapping("/{id}/cancel")
    public TaskDtos.TaskView cancel(
            @AuthenticationPrincipal UserPrincipal principal,
            @PathVariable String id) {
        taskService.getOwnedTask(principal.id(), id);
        orchestrator.cancelTask(id);
        return taskService.getTaskView(principal.id(), id);
    }
}
