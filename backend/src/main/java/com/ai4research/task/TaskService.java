package com.ai4research.task;

import com.ai4research.common.ApiException;
import com.ai4research.common.PageResponse;
import com.ai4research.project.Project;
import com.ai4research.project.ProjectRepository;
import com.ai4research.quota.DailyQuotaService;
import com.ai4research.quota.QuotaResponse;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

@Service
public class TaskService {

    private final ResearchTaskRepository taskRepository;
    private final TaskRunRepository runRepository;
    private final ProjectRepository projectRepository;
    private final DailyQuotaService quotaService;
    private final ObjectMapper objectMapper;

    public TaskService(ResearchTaskRepository taskRepository,
                       TaskRunRepository runRepository,
                       ProjectRepository projectRepository,
                       DailyQuotaService quotaService,
                       ObjectMapper objectMapper) {
        this.taskRepository = taskRepository;
        this.runRepository = runRepository;
        this.projectRepository = projectRepository;
        this.quotaService = quotaService;
        this.objectMapper = objectMapper;
    }

    @Transactional
    public TaskCreationOutcome createTask(Long userId, TaskDtos.CreateTaskRequest request, String idempotencyKey) {
        String normalizedKey = normalizeIdempotencyKey(idempotencyKey);
        if (normalizedKey != null) {
            ResearchTask existing = taskRepository
                    .findByUserIdAndIdempotencyKey(userId, normalizedKey)
                    .orElse(null);
            if (existing != null) {
                return new TaskCreationOutcome(toResponse(existing, userId), false);
            }
        }

        Map<String, Object> options = normalizeOptions(request.options());
        Project project = projectRepository.findFirstByOwnerIdOrderByCreatedAtAsc(userId).orElseGet(() -> {
            Project created = new Project(
                    UUID.randomUUID().toString(),
                    userId,
                    "默认研究项目",
                    "系统自动创建的默认研究项目");
            return projectRepository.saveAndFlush(created);
        });

        if (!quotaService.tryConsume(userId)) {
            QuotaResponse quota = quotaService.snapshot(userId);
            throw new ApiException(
                    HttpStatus.TOO_MANY_REQUESTS,
                    "QUOTA_EXCEEDED",
                    "今日研究任务次数已用完，请明天再试",
                    Map.of("quota", quota));
        }

        List<String> keywords = normalizeKeywords(request.keywords());
        ResearchTask task = new ResearchTask();
        task.setId(UUID.randomUUID().toString());
        task.setUserId(userId);
        task.setProjectId(project.getId());
        task.setQuestion(request.question().trim());
        task.setKeywordsJson(toJson(keywords));
        task.setOptionsJson(toJson(options));
        task.setStatus(TaskStatus.PENDING);
        task.setProgress(0);
        task.setIdempotencyKey(normalizedKey);
        task.setLastEventSeq(0L);
        taskRepository.saveAndFlush(task);

        TaskRun run = new TaskRun();
        run.setId(UUID.randomUUID().toString());
        run.setTaskId(task.getId());
        run.setUserId(userId);
        run.setRunId(UUID.randomUUID().toString());
        run.setStatus(RunStatus.PENDING);
        runRepository.saveAndFlush(run);

        return new TaskCreationOutcome(new TaskDtos.CreateTaskResponse(toView(task, run), quotaService.snapshot(userId)), true);
    }

    @Transactional
    public TaskCreationOutcome rerunCancelledTask(Long userId, String sourceTaskId, String idempotencyKey) {
        ResearchTask source = getOwnedTask(userId, sourceTaskId);
        if (source.getStatus() != TaskStatus.CANCELLED) {
            throw new ApiException(
                    HttpStatus.BAD_REQUEST,
                    "TASK_NOT_CANCELLED",
                    "只有已取消的任务可以重新运行");
        }
        TaskDtos.CreateTaskRequest request = new TaskDtos.CreateTaskRequest(
                source.getQuestion(),
                parseKeywords(source.getKeywordsJson()),
                parseOptions(source.getOptionsJson()));
        return createTask(userId, request, idempotencyKey);
    }

    @Transactional(readOnly = true)
    public PageResponse<TaskDtos.TaskView> listTasks(Long userId, int page, int size) {
        int safePage = Math.max(0, page);
        int safeSize = Math.min(100, Math.max(1, size));
        Page<ResearchTask> result = taskRepository.findByUserIdOrderByCreatedAtDesc(
                userId, PageRequest.of(safePage, safeSize));
        List<TaskDtos.TaskView> items = result.getContent().stream()
                .map(this::toView)
                .toList();
        return new PageResponse<>(items, result.getNumber(), result.getSize(), result.getTotalElements());
    }

    @Transactional(readOnly = true)
    public TaskDtos.TaskView getTaskView(Long userId, String taskId) {
        ResearchTask task = getOwnedTask(userId, taskId);
        return toView(task);
    }

    @Transactional(readOnly = true)
    public ResearchTask getOwnedTask(Long userId, String taskId) {
        return taskRepository.findByIdAndUserId(taskId, userId)
                .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "TASK_NOT_FOUND", "任务不存在"));
    }

    private TaskDtos.CreateTaskResponse toResponse(ResearchTask task, Long userId) {
        return new TaskDtos.CreateTaskResponse(toView(task), quotaService.snapshot(userId));
    }

    private TaskDtos.TaskView toView(ResearchTask task) {
        TaskRun run = runRepository.findFirstByTaskIdOrderByCreatedAtDesc(task.getId()).orElse(null);
        return toView(task, run);
    }

    private TaskDtos.TaskView toView(ResearchTask task, TaskRun run) {
        return new TaskDtos.TaskView(
                task.getId(),
                task.getQuestion(),
                parseKeywords(task.getKeywordsJson()),
                task.getStatus(),
                task.getProgress(),
                task.getCurrentNode(),
                task.getCurrentAgent(),
                task.getErrorMessage(),
                run == null ? null : run.getRunId(),
                task.getCreatedAt(),
                task.getUpdatedAt(),
                task.getStartedAt(),
                task.getFinishedAt());
    }

    private List<String> parseKeywords(String json) {
        if (json == null || json.isBlank()) {
            return List.of();
        }
        try {
            List<String> values = objectMapper.readValue(json, new TypeReference<>() {});
            return values == null ? List.of() : values;
        } catch (Exception ex) {
            return List.of();
        }
    }

    private Map<String, Object> parseOptions(String json) {
        if (json == null || json.isBlank()) {
            return Map.of();
        }
        try {
            Map<String, Object> values = objectMapper.readValue(
                    json,
                    new TypeReference<Map<String, Object>>() {});
            return values == null ? Map.of() : values;
        } catch (Exception ex) {
            return Map.of();
        }
    }

    private List<String> normalizeKeywords(List<String> input) {
        if (input == null) {
            return List.of();
        }
        Set<String> values = new LinkedHashSet<>();
        for (String keyword : input) {
            if (keyword == null) {
                continue;
            }
            String trimmed = keyword.trim();
            if (!trimmed.isEmpty()) {
                values.add(trimmed);
            }
            if (values.size() >= 20) {
                break;
            }
        }
        return new ArrayList<>(values);
    }

    static Map<String, Object> normalizeOptions(Map<String, Object> input) {
        if (input == null || input.isEmpty()) {
            return Map.of();
        }
        Map<String, Object> options = new LinkedHashMap<>(input);
        Object raw = options.get("reference_count");
        if (raw == null) {
            return options;
        }
        int count;
        if (raw instanceof Number number) {
            double value = number.doubleValue();
            if (!Double.isFinite(value) || value != Math.rint(value)) {
                throw invalidReferenceCount();
            }
            count = number.intValue();
        } else if (raw instanceof String text) {
            String trimmed = text.trim();
            if (trimmed.isEmpty()) {
                options.remove("reference_count");
                return options;
            }
            try {
                count = Integer.parseInt(trimmed);
            } catch (NumberFormatException ex) {
                throw invalidReferenceCount();
            }
        } else {
            throw invalidReferenceCount();
        }
        if (count < 2 || count > 200) {
            throw invalidReferenceCount();
        }
        options.put("reference_count", count);
        return options;
    }

    private static ApiException invalidReferenceCount() {
        return new ApiException(
                HttpStatus.BAD_REQUEST,
                "INVALID_REFERENCE_COUNT",
                "参考文献数量需要在 2 到 200 之间");
    }

    private String normalizeIdempotencyKey(String key) {
        if (key == null || key.isBlank()) {
            return null;
        }
        String trimmed = key.trim();
        if (trimmed.length() > 128) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_IDEMPOTENCY_KEY", "Idempotency-Key 过长");
        }
        return trimmed;
    }

    private String toJson(Object value) {
        try {
            return objectMapper.writeValueAsString(value);
        } catch (Exception ex) {
            throw new IllegalStateException("Failed to serialize task metadata", ex);
        }
    }
}
