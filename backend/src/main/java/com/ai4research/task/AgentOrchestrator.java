package com.ai4research.task;

import com.ai4research.agent.AgentClient;
import com.ai4research.agent.AgentDtos;
import com.ai4research.common.ApiException;
import com.ai4research.common.TimeUtil;
import com.ai4research.config.AppProperties;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.annotation.PreDestroy;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;

import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;

@Service
public class AgentOrchestrator {

    private static final Logger log = LoggerFactory.getLogger(AgentOrchestrator.class);

    private final ResearchTaskRepository taskRepository;
    private final TaskRunRepository runRepository;
    private final AgentClient agentClient;
    private final TaskEventService eventService;
    private final TaskEventBroker eventBroker;
    private final AppProperties properties;
    private final ObjectMapper objectMapper;
    private final ExecutorService executor = Executors.newVirtualThreadPerTaskExecutor();
    private final Set<String> inFlight = ConcurrentHashMap.newKeySet();

    public AgentOrchestrator(ResearchTaskRepository taskRepository,
                             TaskRunRepository runRepository,
                             AgentClient agentClient,
                             TaskEventService eventService,
                             TaskEventBroker eventBroker,
                             AppProperties properties,
                             ObjectMapper objectMapper) {
        this.taskRepository = taskRepository;
        this.runRepository = runRepository;
        this.agentClient = agentClient;
        this.eventService = eventService;
        this.eventBroker = eventBroker;
        this.properties = properties;
        this.objectMapper = objectMapper;
    }

    public void startAsync(String taskId) {
        if (!inFlight.add(taskId)) {
            return;
        }
        try {
            executor.submit(() -> {
                try {
                    startAndStream(taskId);
                } catch (Exception ex) {
                    log.error("Unhandled orchestrator error for task {}", taskId, ex);
                } finally {
                    inFlight.remove(taskId);
                }
            });
        } catch (RuntimeException ex) {
            inFlight.remove(taskId);
            throw ex;
        }
    }

    /**
     * Resumes the paused Agent graph after an outline confirmation.
     * The Agent call is synchronous so the API can report an unavailable Agent without
     * consuming the confirmation; event streaming then runs asynchronously.
     */
    /**
     * Re-attaches to an existing Agent run after a backend restart or a lost stream.
     * Used by the recovery scanner; no new Agent run is created.
     */
    public void recoverAsync(String taskId) {
        if (!inFlight.add(taskId)) {
            return;
        }
        try {
            executor.submit(() -> {
                try {
                    recoverTask(taskId);
                } catch (Exception ex) {
                    log.error("Unhandled recovery error for task {}", taskId, ex);
                } finally {
                    inFlight.remove(taskId);
                }
            });
        } catch (RuntimeException ex) {
            inFlight.remove(taskId);
            throw ex;
        }
    }

    private void recoverTask(String taskId) {
        ResearchTask task = taskRepository.findById(taskId).orElse(null);
        if (task == null
                || task.getStatus().isTerminal()
                || task.getStatus() == TaskStatus.AWAITING_CONFIRM
                || task.getStatus() == TaskStatus.PENDING) {
            return;
        }
        TaskRun run = runRepository.findFirstByTaskIdOrderByCreatedAtDesc(taskId).orElse(null);
        if (run == null) {
            return;
        }
        log.info("Re-attaching task {} to Agent run {} from seq {}", taskId, run.getRunId(), task.getLastEventSeq());
        streamTask(taskId, run.getRunId(), task.getLastEventSeq());
    }

    public void confirmOutlineAsync(String taskId, String outline) {
        ResearchTask task = taskRepository.findById(taskId)
                .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "TASK_NOT_FOUND", "任务不存在"));
        if (task.getStatus() != TaskStatus.AWAITING_CONFIRM) {
            throw new ApiException(HttpStatus.CONFLICT, "TASK_NOT_AWAITING_CONFIRM", "任务当前不在等待确认状态");
        }
        TaskRun run = runRepository.findFirstByTaskIdOrderByCreatedAtDesc(taskId)
                .orElseThrow(() -> new ApiException(HttpStatus.INTERNAL_SERVER_ERROR, "RUN_NOT_FOUND", "任务运行不存在"));
        if (!inFlight.add(taskId)) {
            throw new ApiException(HttpStatus.CONFLICT, "TASK_BUSY", "任务正在处理中，请稍后重试");
        }
        long lastSeq = task.getLastEventSeq();
        try {
            agentClient.resumeRun(run.getRunId(), outline);
        } catch (RuntimeException ex) {
            inFlight.remove(taskId);
            log.warn("Agent resume rejected for task {}: {}", taskId, ex.getMessage());
            throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "AGENT_UNAVAILABLE", "智能体服务暂时不可用，请稍后重试");
        }
        try {
            executor.submit(() -> {
                try {
                    streamTask(taskId, run.getRunId(), lastSeq);
                } catch (Exception ex) {
                    log.error("Unhandled resumed orchestrator error for task {}", taskId, ex);
                } finally {
                    inFlight.remove(taskId);
                }
            });
        } catch (RuntimeException ex) {
            inFlight.remove(taskId);
            throw ex;
        }
    }

    /**
     * Cancels the business task immediately and asks the Agent to stop as a best-effort follow-up.
     */
    public void cancelTask(String taskId) {
        ResearchTask task = taskRepository.findById(taskId).orElse(null);
        if (task == null || task.getStatus().isTerminal()) {
            return;
        }
        TaskRun run = runRepository.findFirstByTaskIdOrderByCreatedAtDesc(taskId).orElse(null);
        String runId = run == null ? null : run.getRunId();
        TaskEventService.ProcessedEvent event =
                eventService.recordCancellation(taskId, runId, "任务已取消");
        if (event != null) {
            eventBroker.publish(taskId, event);
        }
        if (runId != null) {
            try {
                agentClient.cancelRun(runId);
            } catch (RuntimeException ex) {
                log.warn("Agent cancellation failed for task {}: {}", taskId, ex.getMessage());
            }
        }
    }

    /**
     * Re-opens a failed task. The Agent either resumes its failed run from the
     * latest Checkpoint, or re-attaches an already running run whose event stream
     * the backend lost. The API call is synchronous so an unavailable Agent does
     * not change the task status.
     */
    public void retryFailedTask(String taskId) {
        ResearchTask task = taskRepository.findById(taskId)
                .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "TASK_NOT_FOUND", "任务不存在"));
        if (task.getStatus() != TaskStatus.FAILED) {
            throw new ApiException(HttpStatus.CONFLICT, "TASK_NOT_RETRYABLE", "只有失败的任务可以从失败处重试");
        }
        TaskRun run = runRepository.findFirstByTaskIdOrderByCreatedAtDesc(taskId)
                .orElseThrow(() -> new ApiException(HttpStatus.INTERNAL_SERVER_ERROR, "RUN_NOT_FOUND", "任务运行记录不存在"));
        if (!inFlight.add(taskId)) {
            throw new ApiException(HttpStatus.CONFLICT, "TASK_BUSY", "任务正在处理中，请稍后重试");
        }
        try {
            agentClient.retryRun(run.getRunId());
        } catch (AgentClient.AgentClientException ex) {
            inFlight.remove(taskId);
            if (ex.getHttpStatus() != null && ex.getHttpStatus() == 409) {
                throw new ApiException(
                        HttpStatus.CONFLICT,
                        "TASK_NOT_RETRYABLE",
                        "任务没有可恢复的 Checkpoint，或当前运行状态不支持重试");
            }
            log.warn("Agent retry rejected for task {}: {}", taskId, ex.getMessage());
            throw new ApiException(
                    HttpStatus.SERVICE_UNAVAILABLE,
                    "AGENT_UNAVAILABLE",
                    "智能体服务暂时不可用，请稍后重试");
        } catch (RuntimeException ex) {
            inFlight.remove(taskId);
            log.error("Agent retry failed for task {} with unexpected error", taskId, ex);
            throw new ApiException(
                    HttpStatus.SERVICE_UNAVAILABLE,
                    "AGENT_UNAVAILABLE",
                    "智能体服务暂时不可用，请稍后重试");
        }

        ResearchTask fresh = taskRepository.findById(taskId).orElse(task);
        if (fresh.getStatus() == TaskStatus.FAILED) {
            fresh.setStatus(TaskStatus.RETRYING);
            fresh.setErrorMessage(null);
            fresh.setFinishedAt(null);
            if (fresh.getStartedAt() == null) {
                fresh.setStartedAt(TimeUtil.now());
            }
            taskRepository.save(fresh);
        }
        long lastSeq = fresh.getLastEventSeq();
        try {
            executor.submit(() -> {
                try {
                    streamTask(taskId, run.getRunId(), lastSeq);
                } catch (Exception ex) {
                    log.error("Unhandled retry orchestrator error for task {}", taskId, ex);
                } finally {
                    inFlight.remove(taskId);
                }
            });
        } catch (RuntimeException ex) {
            inFlight.remove(taskId);
            throw ex;
        }
    }

    private void startAndStream(String taskId) {
        ResearchTask task = taskRepository.findById(taskId).orElse(null);
        if (task == null || task.getStatus().isTerminal()) {
            return;
        }
        TaskRun run = runRepository.findFirstByTaskIdOrderByCreatedAtDesc(taskId).orElse(null);
        if (run == null) {
            log.error("Task {} has no run; cannot start agent", taskId);
            return;
        }

        String agentRunId = run.getRunId();
        List<String> keywords = readStringList(task.getKeywordsJson());
        Map<String, Object> options = readMap(task.getOptionsJson());
        AgentDtos.StartRunRequest request = new AgentDtos.StartRunRequest(
                agentRunId,
                task.getId(),
                task.getUserId(),
                task.getQuestion(),
                keywords,
                options);
        try {
            AgentDtos.StartRunResponse response = agentClient.startRun(request);
            if (response.runId() != null && !response.runId().isBlank() && !response.runId().equals(agentRunId)) {
                throw new AgentClient.AgentClientException("Agent returned a different run_id for task " + taskId);
            }
        } catch (AgentClient.AgentClientException ex) {
            log.warn("Agent unavailable for task {}: {}", taskId, ex.getMessage());
            recordFailure(taskId, agentRunId, "Agent 服务暂不可用，请稍后重试");
            return;
        } catch (RuntimeException ex) {
            log.error("Agent start failed for task {} with unexpected error", taskId, ex);
            recordFailure(taskId, agentRunId, "任务执行出现异常，请稍后重试");
            return;
        }
        streamTask(taskId, agentRunId, 0L);
    }

    private void streamTask(String taskId, String agentRunId, long lastSeq) {
        StreamOutcome outcome = streamAgentEvents(taskId, agentRunId, lastSeq);
        if (outcome == StreamOutcome.ERROR) {
            recordFailure(taskId, agentRunId, "Agent 服务事件流中断，任务执行未完成");
        }
    }

    private StreamOutcome streamAgentEvents(String taskId, String agentRunId, long initialSeq) {
        long lastSeq = initialSeq;
        int maxReconnects = Math.max(0, properties.getAgent().getStreamMaxReconnects());
        int attempts = 0;

        while (true) {
            AtomicLong currentSeq = new AtomicLong(lastSeq);
            AtomicBoolean sawTerminal = new AtomicBoolean(false);
            try {
                agentClient.streamEvents(agentRunId, lastSeq, raw -> {
                    TaskEventService.ProcessedEvent event =
                            eventService.handleAgentEvent(taskId, agentRunId, raw);
                    if (event == null) {
                        return;
                    }
                    currentSeq.set(Math.max(currentSeq.get(), event.seq()));
                    eventBroker.publish(taskId, event);
                    if (isTerminalEvent(event.type())) {
                        sawTerminal.set(true);
                    }
                });
                lastSeq = currentSeq.get();
                if (sawTerminal.get()) {
                    return StreamOutcome.TERMINAL;
                }
            } catch (RuntimeException ex) {
                log.warn("Agent event stream failed for task {}: {}", taskId, ex.getClass().getSimpleName());
                lastSeq = currentSeq.get();
            }

            TaskStatus latest = taskRepository.findById(taskId)
                    .map(ResearchTask::getStatus)
                    .orElse(null);
            if (latest != null) {
                if (latest.isTerminal()) {
                    return StreamOutcome.TERMINAL;
                }
                if (latest == TaskStatus.AWAITING_CONFIRM) {
                    return StreamOutcome.AWAITING_CONFIRM;
                }
            }

            attempts++;
            if (attempts > maxReconnects) {
                return StreamOutcome.ERROR;
            }
            try {
                Thread.sleep(1000L * attempts);
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
                return StreamOutcome.ERROR;
            }
        }
    }

    private void recordFailure(String taskId, String runId, String message) {
        TaskEventService.ProcessedEvent event = eventService.recordFailure(taskId, runId, message);
        if (event != null) {
            eventBroker.publish(taskId, event);
        }
    }

    private boolean isTerminalEvent(String type) {
        return "run.completed".equals(type) || "run.failed".equals(type) || "run.cancelled".equals(type);
    }

    private List<String> readStringList(String json) {
        if (json == null || json.isBlank()) {
            return List.of();
        }
        try {
            List<String> result = objectMapper.readValue(json, new TypeReference<>() {});
            return result == null ? List.of() : result;
        } catch (Exception ex) {
            return List.of();
        }
    }

    private Map<String, Object> readMap(String json) {
        if (json == null || json.isBlank()) {
            return Map.of();
        }
        try {
            Map<String, Object> result = objectMapper.readValue(json, new TypeReference<>() {});
            return result == null ? Map.of() : result;
        } catch (Exception ex) {
            return Map.of();
        }
    }

    private enum StreamOutcome {
        TERMINAL,
        AWAITING_CONFIRM,
        ERROR
    }

    @PreDestroy
    public void shutdown() {
        executor.shutdownNow();
    }
}
