package com.ai4research.task;

import com.ai4research.common.ApiException;
import com.ai4research.config.AppProperties;
import com.ai4research.storage.MinioStorageService;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Map;

@Service
public class ModelUsageService {

    private static final Logger log = LoggerFactory.getLogger(ModelUsageService.class);
    private static final String RESULT_KIND = "result_json";

    private final ModelUsageRepository usageRepository;
    private final ResearchTaskRepository taskRepository;
    private final TaskRunRepository runRepository;
    private final TaskArtifactRepository artifactRepository;
    private final MinioStorageService storageService;
    private final ObjectMapper objectMapper;
    private final AppProperties properties;

    public ModelUsageService(ModelUsageRepository usageRepository,
                             ResearchTaskRepository taskRepository,
                             TaskRunRepository runRepository,
                             TaskArtifactRepository artifactRepository,
                             MinioStorageService storageService,
                             ObjectMapper objectMapper,
                             AppProperties properties) {
        this.usageRepository = usageRepository;
        this.taskRepository = taskRepository;
        this.runRepository = runRepository;
        this.artifactRepository = artifactRepository;
        this.storageService = storageService;
        this.objectMapper = objectMapper;
        this.properties = properties;
    }

    /**
     * Persists per-node usage from the Agent result artifact. Safe to call repeatedly.
     */
    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public void syncFromResult(ResearchTask task, TaskRun run, String resultJson) {
        if (resultJson == null || resultJson.isBlank()) {
            return;
        }
        JsonNode root;
        try {
            root = objectMapper.readTree(resultJson);
        } catch (Exception ex) {
            log.warn("Could not parse result usage for task {}", task.getId());
            return;
        }
        JsonNode modelUsage = root.path("model_usage");
        if (!modelUsage.isObject()) {
            return;
        }

        for (Map.Entry<String, JsonNode> field : iterable(modelUsage.fields())) {
            JsonNode value = field.getValue();
            if (value == null || !value.isObject()) {
                continue;
            }
            String node = value.hasNonNull("node") ? value.get("node").asText() : field.getKey();
            if (node == null || node.isBlank()) {
                continue;
            }
            String kind = value.hasNonNull("kind") ? value.get("kind").asText() : "chat";
            String model = value.hasNonNull("model") ? value.get("model").asText() : null;
            JsonNode usage = value.path("usage");
            long prompt = tokens(usage, "prompt_tokens");
            long completion = tokens(usage, "completion_tokens");
            long total = tokens(usage, "total_tokens");
            if (total <= 0) {
                total = prompt + completion;
            }

            String safeNode = truncate(node, 64);
            String safeKind = truncate(kind == null || kind.isBlank() ? "chat" : kind, 32);
            ModelUsage record = usageRepository
                    .findByTaskIdAndKindAndNode(task.getId(), safeKind, safeNode)
                    .orElseGet(ModelUsage::new);
            record.setTaskId(task.getId());
            record.setUserId(task.getUserId());
            record.setRunId(run == null ? null : run.getRunId());
            record.setNode(safeNode);
            record.setKind(safeKind);
            record.setModel(truncate(model, 128));
            record.setPromptTokens(prompt);
            record.setCompletionTokens(completion);
            record.setTotalTokens(total);
            record.setUsageJson(value.toString());
            usageRepository.save(record);
        }
    }

    public TaskDtos.TaskUsageResponse getUsage(Long userId, String taskId) {
        ResearchTask task = taskRepository.findByIdAndUserId(taskId, userId)
                .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "TASK_NOT_FOUND", "任务不存在"));
        List<ModelUsage> rows = usageRepository.findByTaskIdAndUserIdOrderByIdAsc(taskId, userId);
        if (rows.isEmpty() && task.getStatus() == TaskStatus.COMPLETED) {
            backfillFromResult(task);
            rows = usageRepository.findByTaskIdAndUserIdOrderByIdAsc(taskId, userId);
        }

        long promptTotal = rows.stream().mapToLong(ModelUsage::getPromptTokens).sum();
        long completionTotal = rows.stream().mapToLong(ModelUsage::getCompletionTokens).sum();
        long total = rows.stream().mapToLong(ModelUsage::getTotalTokens).sum();
        long limit = Math.max(0L, properties.getAgent().getTokenBudget());
        long remaining = limit > 0 ? Math.max(0L, limit - total) : -1L;
        List<TaskDtos.TaskUsageItem> items = rows.stream()
                .sorted(Comparator.comparing(ModelUsage::getNode).thenComparing(ModelUsage::getKind))
                .map(row -> new TaskDtos.TaskUsageItem(
                        row.getNode(),
                        row.getKind(),
                        row.getModel(),
                        row.getPromptTokens(),
                        row.getCompletionTokens(),
                        row.getTotalTokens()))
                .toList();
        return new TaskDtos.TaskUsageResponse(
                taskId,
                items,
                promptTotal,
                completionTotal,
                total,
                limit,
                remaining,
                limit > 0 && total > limit);
    }

    private void backfillFromResult(ResearchTask task) {
        try {
            TaskArtifact artifact = artifactRepository.findByTaskIdAndKind(task.getId(), RESULT_KIND)
                    .orElse(null);
            if (artifact == null) {
                return;
            }
            String prefix = "users/" + task.getUserId() + "/tasks/" + task.getId() + "/";
            if (!artifact.getObjectKey().startsWith(prefix)) {
                return;
            }
            TaskRun run = runRepository.findFirstByTaskIdOrderByCreatedAtDesc(task.getId()).orElse(null);
            String resultJson = storageService.downloadText(artifact.getObjectKey());
            syncFromResult(task, run, resultJson);
        } catch (Exception ex) {
            log.warn("Could not backfill model usage for task {}: {}", task.getId(), ex.getClass().getSimpleName());
        }
    }

    private long tokens(JsonNode usage, String field) {
        if (usage == null || !usage.has(field) || !usage.get(field).isNumber()) {
            return 0L;
        }
        return Math.max(0L, usage.get(field).asLong());
    }

    private String truncate(String value, int maxLength) {
        if (value == null) {
            return null;
        }
        return value.length() <= maxLength ? value : value.substring(0, maxLength);
    }

    private <T> Iterable<T> iterable(java.util.Iterator<T> iterator) {
        List<T> values = new ArrayList<>();
        iterator.forEachRemaining(values::add);
        return values;
    }
}
