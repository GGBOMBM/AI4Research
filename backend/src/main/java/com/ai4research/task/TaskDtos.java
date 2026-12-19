package com.ai4research.task;

import com.ai4research.quota.QuotaResponse;
import com.fasterxml.jackson.databind.JsonNode;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;

public final class TaskDtos {

    private TaskDtos() {
    }

    public record CreateTaskRequest(
            @NotBlank(message = "研究问题不能为空")
            @Size(min = 3, max = 2000, message = "研究问题长度需为 3-2000 个字符")
            String question,
            @Size(max = 20, message = "关键词最多 20 个")
            List<@Size(max = 100, message = "单个关键词不能超过 100 个字符") String> keywords,
            Map<String, Object> options
    ) {
    }

    public record TaskView(
            String id,
            String question,
            List<String> keywords,
            TaskStatus status,
            int progress,
            String currentNode,
            String currentAgent,
            String error,
            String runId,
            LocalDateTime createdAt,
            LocalDateTime updatedAt,
            LocalDateTime startedAt,
            LocalDateTime finishedAt
    ) {
    }

    public record CreateTaskResponse(
            TaskView task,
            QuotaResponse quota
    ) {
    }

    public record ConfirmOutlineRequest(
            @Size(max = 8000, message = "大纲不能超过 8000 个字符")
            String outline
    ) {
    }

    public record ReviewResponse(
            String reportMarkdown,
            JsonNode result
    ) {
    }

    public record TaskUsageItem(
            String node,
            String kind,
            String model,
            long promptTokens,
            long completionTokens,
            long totalTokens
    ) {
    }

    public record TaskUsageResponse(
            String taskId,
            List<TaskUsageItem> items,
            long promptTokens,
            long completionTokens,
            long totalTokens,
            long tokenLimit,
            long remainingTokens,
            boolean budgetExceeded
    ) {
    }
}
