package com.ai4research.task;

import com.ai4research.common.TimeUtil;
import com.ai4research.storage.MinioStorageService;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.OffsetDateTime;
import java.util.UUID;

@Service
public class TaskEventService {

    private static final Logger log = LoggerFactory.getLogger(TaskEventService.class);
    private static final String EVENT_TYPE_COMPLETED = "run.completed";
    private static final String EVENT_TYPE_FAILED = "run.failed";
    private static final String EVENT_TYPE_CANCELLED = "run.cancelled";
    private static final String EVENT_TYPE_RETRIED = "run.retried";
    private static final String ARTIFACT_CREATED = "artifact.created";

    private final ResearchTaskRepository taskRepository;
    private final TaskRunRepository runRepository;
    private final TaskEventRepository eventRepository;
    private final TaskArtifactRepository artifactRepository;
    private final MinioStorageService storageService;
    private final ModelUsageService modelUsageService;
    private final ObjectMapper objectMapper;

    public TaskEventService(ResearchTaskRepository taskRepository,
                            TaskRunRepository runRepository,
                            TaskEventRepository eventRepository,
                            TaskArtifactRepository artifactRepository,
                            MinioStorageService storageService,
                            ModelUsageService modelUsageService,
                            ObjectMapper objectMapper) {
        this.taskRepository = taskRepository;
        this.runRepository = runRepository;
        this.eventRepository = eventRepository;
        this.artifactRepository = artifactRepository;
        this.storageService = storageService;
        this.modelUsageService = modelUsageService;
        this.objectMapper = objectMapper;
    }

    /**
     * Persists an agent event, updates the task/run state, and extracts artifacts.
     * Returns null for duplicate sequence numbers.
     */
    @Transactional
    public ProcessedEvent handleAgentEvent(String expectedTaskId, String expectedRunId, String rawJson) {
        JsonNode root;
        try {
            root = objectMapper.readTree(rawJson);
        } catch (Exception ex) {
            throw new IllegalArgumentException("Agent event is not valid JSON");
        }
        if (root == null || !root.isObject()) {
            throw new IllegalArgumentException("Agent event must be a JSON object");
        }

        String taskId = root.path("task_id").asText(null);
        String runId = root.path("run_id").asText(null);
        String type = root.path("type").asText(null);
        long seq = root.path("seq").asLong(0L);
        if (!expectedTaskId.equals(taskId) || !expectedRunId.equals(runId)) {
            throw new IllegalArgumentException("Agent event scope mismatch");
        }
        if (type == null || type.isBlank() || seq <= 0) {
            throw new IllegalArgumentException("Agent event is missing type or seq");
        }

        if (eventRepository.existsByRunIdAndSeq(runId, seq)) {
            return null;
        }

        ResearchTask task = taskRepository.findById(expectedTaskId)
                .orElseThrow(() -> new IllegalStateException("Task not found for event: " + expectedTaskId));
        if (task.getStatus().isTerminal()
                && !(EVENT_TYPE_RETRIED.equals(type) && task.getStatus() == TaskStatus.FAILED)) {
            return null;
        }
        TaskRun run = runRepository.findByRunId(runId)
                .orElseThrow(() -> new IllegalStateException("Run not found for event: " + runId));
        if (!run.getTaskId().equals(task.getId())) {
            throw new IllegalStateException("Run does not belong to task");
        }

        JsonNode data = root.path("data");
        if (!data.isObject()) {
            data = objectMapper.createObjectNode();
        }

        if (ARTIFACT_CREATED.equals(type)) {
            handleArtifact(task, run, data);
        }

        TaskEvent event = new TaskEvent();
        event.setTaskId(taskId);
        event.setRunId(runId);
        event.setUserId(task.getUserId());
        event.setSeq(seq);
        event.setNode(textOrNull(root, "node"));
        event.setAgent(textOrNull(root, "agent"));
        event.setEventType(type);
        event.setStatus(textOrNull(root, "status"));
        event.setPayloadJson(rawJson);
        eventRepository.save(event);

        updateTaskAndRun(task, run, type, root, data);
        taskRepository.save(task);
        runRepository.save(run);

        return new ProcessedEvent(seq, type, rawJson);
    }

    /**
     * Creates a terminal failure event when the Spring -> Agent connection itself fails.
     */
    @Transactional
    public ProcessedEvent recordFailure(String taskId, String runId, String failureMessage) {
        ResearchTask task = taskRepository.findById(taskId).orElse(null);
        if (task == null || task.getStatus().isTerminal()) {
            return null;
        }
        TaskRun run = runRepository.findByRunId(runId).orElse(null);
        if (run == null) {
            return null;
        }

        long maxSeq = eventRepository.findFirstByRunIdOrderBySeqDesc(runId)
                .map(TaskEvent::getSeq)
                .orElse(0L);
        long seq = Math.max(task.getLastEventSeq(), maxSeq) + 1;
        String safeMessage = sanitizeMessage(failureMessage);

        ObjectNode root = objectMapper.createObjectNode();
        root.put("schema_version", 1);
        root.put("run_id", runId);
        root.put("task_id", taskId);
        root.put("seq", seq);
        root.put("node", "system");
        root.put("agent", "Spring Boot");
        root.put("type", EVENT_TYPE_FAILED);
        root.put("status", "failed");
        ObjectNode data = root.putObject("data");
        data.put("task_status", TaskStatus.FAILED.name());
        data.put("progress", task.getProgress());
        data.put("message", safeMessage);
        data.put("error", safeMessage);
        root.put("ts", OffsetDateTime.now(TimeUtil.ZONE).toString());

        String rawJson;
        try {
            rawJson = objectMapper.writeValueAsString(root);
            JsonNode parsed = objectMapper.readTree(rawJson);
            TaskEvent event = new TaskEvent();
            event.setTaskId(taskId);
            event.setRunId(runId);
            event.setUserId(task.getUserId());
            event.setSeq(seq);
            event.setNode("system");
            event.setAgent("Spring Boot");
            event.setEventType(EVENT_TYPE_FAILED);
            event.setStatus("failed");
            event.setPayloadJson(rawJson);
            eventRepository.save(event);

            updateTaskAndRun(task, run, EVENT_TYPE_FAILED, parsed, parsed.path("data"));
            taskRepository.save(task);
            runRepository.save(run);
            return new ProcessedEvent(seq, EVENT_TYPE_FAILED, rawJson);
        } catch (Exception ex) {
            throw new IllegalStateException("Failed to record synthetic task failure", ex);
        }
    }

    /**
     * Records a business-level cancellation immediately. The Agent cancellation is best-effort;
     * the task remains cancelled even if the Agent is unavailable.
     */
    @Transactional
    public ProcessedEvent recordCancellation(String taskId, String runId, String cancellationMessage) {
        ResearchTask task = taskRepository.findById(taskId).orElse(null);
        if (task == null || task.getStatus().isTerminal()) {
            return null;
        }
        TaskRun run = runId == null ? null : runRepository.findByRunId(runId).orElse(null);
        if (run == null) {
            return null;
        }

        long maxSeq = eventRepository.findFirstByRunIdOrderBySeqDesc(runId)
                .map(TaskEvent::getSeq)
                .orElse(0L);
        long seq = Math.max(task.getLastEventSeq(), maxSeq) + 1;
        String safeMessage = sanitizeMessage(cancellationMessage);

        ObjectNode root = objectMapper.createObjectNode();
        root.put("schema_version", 1);
        root.put("run_id", runId);
        root.put("task_id", taskId);
        root.put("seq", seq);
        root.put("node", "run");
        root.put("agent", "Spring Boot");
        root.put("type", EVENT_TYPE_CANCELLED);
        root.put("status", "cancelled");
        ObjectNode data = root.putObject("data");
        data.put("task_status", TaskStatus.CANCELLED.name());
        data.put("progress", task.getProgress());
        data.put("message", safeMessage);
        data.put("error", safeMessage);
        root.put("ts", OffsetDateTime.now(TimeUtil.ZONE).toString());

        try {
            String rawJson = objectMapper.writeValueAsString(root);
            JsonNode parsed = objectMapper.readTree(rawJson);
            TaskEvent event = new TaskEvent();
            event.setTaskId(taskId);
            event.setRunId(runId);
            event.setUserId(task.getUserId());
            event.setSeq(seq);
            event.setNode("run");
            event.setAgent("Spring Boot");
            event.setEventType(EVENT_TYPE_CANCELLED);
            event.setStatus("cancelled");
            event.setPayloadJson(rawJson);
            eventRepository.save(event);

            updateTaskAndRun(task, run, EVENT_TYPE_CANCELLED, parsed, parsed.path("data"));
            taskRepository.save(task);
            runRepository.save(run);
            return new ProcessedEvent(seq, EVENT_TYPE_CANCELLED, rawJson);
        } catch (Exception ex) {
            throw new IllegalStateException("Failed to record synthetic task cancellation", ex);
        }
    }

    private void handleArtifact(ResearchTask task, TaskRun run, JsonNode data) {
        String kind = data.path("kind").asText(null);
        String objectKey = data.path("object_key").asText(null);
        if (kind == null || kind.isBlank() || objectKey == null || objectKey.isBlank()) {
            throw new IllegalArgumentException("Artifact event is missing kind or object_key");
        }
        String prefix = "users/" + task.getUserId() + "/tasks/" + task.getId() + "/";
        if (!objectKey.startsWith(prefix) || objectKey.length() > 512) {
            throw new IllegalArgumentException("Artifact object_key escapes the task/user scope");
        }
        String contentType = data.path("content_type").asText(null);
        String metaJson = data.has("meta") ? data.get("meta").toString() : null;

        TaskArtifact artifact = artifactRepository.findByTaskIdAndKind(task.getId(), kind)
                .orElseGet(() -> {
                    TaskArtifact created = new TaskArtifact();
                    created.setId(UUID.randomUUID().toString());
                    created.setTaskId(task.getId());
                    created.setUserId(task.getUserId());
                    return created;
                });
        artifact.setRunId(run.getRunId());
        artifact.setKind(kind);
        artifact.setObjectKey(objectKey);
        artifact.setContentType(contentType);
        artifact.setMetaJson(metaJson);
        artifactRepository.save(artifact);

        if ("result_json".equals(kind)) {
            try {
                String resultJson = storageService.downloadText(objectKey);
                modelUsageService.syncFromResult(task, run, resultJson);
            } catch (Exception ex) {
                log.warn("Model usage sync skipped for task {}: {}", task.getId(), ex.getClass().getSimpleName());
            }
        }
    }

    private void updateTaskAndRun(ResearchTask task, TaskRun run, String type, JsonNode root, JsonNode data) {
        String node = textOrNull(root, "node");
        String agent = textOrNull(root, "agent");
        task.setCurrentNode(node);
        task.setCurrentAgent(agent);
        task.setLastEventSeq(Math.max(task.getLastEventSeq(), root.path("seq").asLong(0L)));

        if (data.has("progress") && data.get("progress").isNumber()) {
            int progress = Math.max(0, Math.min(100, data.get("progress").asInt()));
            task.setProgress(progress);
        }

        String statusText = data.path("task_status").asText(null);
        if (statusText != null) {
            try {
                TaskStatus status = TaskStatus.valueOf(statusText);
                task.setStatus(status);
            } catch (IllegalArgumentException ignored) {
                // Unknown status values are ignored; the terminal/synthetic branches below are authoritative.
            }
        }

        if (task.getStartedAt() == null) {
            task.setStartedAt(TimeUtil.now());
        }

        if (EVENT_TYPE_RETRIED.equals(type)) {
            task.setStatus(TaskStatus.RETRYING);
            task.setErrorMessage(null);
            task.setFinishedAt(null);
            run.setStatus(RunStatus.RUNNING);
            run.setErrorMessage(null);
            run.setFinishedAt(null);
        }

        if ("run.started".equals(type) || "node.started".equals(type)) {
            if (run.getStatus() == RunStatus.PENDING) {
                run.setStatus(RunStatus.RUNNING);
                run.setStartedAt(TimeUtil.now());
            }
        }

        if (EVENT_TYPE_COMPLETED.equals(type)) {
            task.setStatus(TaskStatus.COMPLETED);
            task.setProgress(100);
            task.setFinishedAt(TimeUtil.now());
            task.setErrorMessage(null);
            run.setStatus(RunStatus.COMPLETED);
            run.setFinishedAt(TimeUtil.now());
            run.setErrorMessage(null);
        } else if (EVENT_TYPE_FAILED.equals(type)) {
            String message = data.path("message").asText(null);
            if (message == null || message.isBlank()) {
                message = data.path("error").asText("任务执行失败");
            }
            String safeMessage = sanitizeMessage(message);
            task.setStatus(TaskStatus.FAILED);
            task.setFinishedAt(TimeUtil.now());
            task.setErrorMessage(safeMessage);
            run.setStatus(RunStatus.FAILED);
            run.setFinishedAt(TimeUtil.now());
            run.setErrorMessage(safeMessage);
        } else if (EVENT_TYPE_CANCELLED.equals(type)) {
            String message = data.path("message").asText("任务已取消");
            String safeMessage = sanitizeMessage(message);
            task.setStatus(TaskStatus.CANCELLED);
            task.setFinishedAt(TimeUtil.now());
            task.setErrorMessage(safeMessage);
            run.setStatus(RunStatus.CANCELLED);
            run.setFinishedAt(TimeUtil.now());
            run.setErrorMessage(safeMessage);
        } else if (run.getStatus() == RunStatus.PENDING) {
            run.setStatus(RunStatus.RUNNING);
            run.setStartedAt(TimeUtil.now());
        }
    }

    private String textOrNull(JsonNode root, String field) {
        JsonNode value = root.get(field);
        if (value == null || value.isNull()) {
            return null;
        }
        String text = value.asText();
        return text == null || text.isBlank() ? null : text;
    }

    private String sanitizeMessage(String message) {
        if (message == null || message.isBlank()) {
            return "任务执行失败";
        }
        String cleaned = message.replace('\n', ' ').replace('\r', ' ').trim();
        return cleaned.length() > 1000 ? cleaned.substring(0, 1000) : cleaned;
    }

    public record ProcessedEvent(long seq, String type, String rawJson) {
    }
}
