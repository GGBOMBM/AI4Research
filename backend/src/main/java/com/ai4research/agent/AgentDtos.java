package com.ai4research.agent;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;

import java.util.List;
import java.util.Map;

public final class AgentDtos {

    private AgentDtos() {
    }

    public record StartRunRequest(
            String runId,
            String taskId,
            Long userId,
            String question,
            List<String> keywords,
            Map<String, Object> options
    ) {
    }

    public record ResumeRunRequest(
            String outline
    ) {
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public record StartRunResponse(
            String runId,
            String taskId,
            String status
    ) {
    }
}
