package com.ai4research.task;

import com.ai4research.common.TimeUtil;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import java.time.Duration;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Set;
import java.util.UUID;

/**
 * Re-attaches orphaned intermediate tasks to their Agent event stream after backend
 * restarts or lost streams. Redis leader election keeps scans lightweight when multiple
 * backend instances are running.
 */
@Component
public class TaskRecoveryService {

    private static final Logger log = LoggerFactory.getLogger(TaskRecoveryService.class);
    private static final Set<TaskStatus> RECOVERABLE = Set.of(
            TaskStatus.PLANNING,
            TaskStatus.SEARCHING,
            TaskStatus.READING,
            TaskStatus.OUTLINING,
            TaskStatus.WRITING,
            TaskStatus.VERIFYING,
            TaskStatus.RETRYING);
    private static final String LEADER_KEY = "ai4r:lock:task-recovery";

    private final ResearchTaskRepository taskRepository;
    private final AgentOrchestrator orchestrator;
    private final StringRedisTemplate redisTemplate;
    private final String instanceId = UUID.randomUUID().toString();
    private final long staleSeconds;

    public TaskRecoveryService(ResearchTaskRepository taskRepository,
                               AgentOrchestrator orchestrator,
                               StringRedisTemplate redisTemplate,
                               @Value("${app.recovery.stale-seconds:120}") long staleSeconds) {
        this.taskRepository = taskRepository;
        this.orchestrator = orchestrator;
        this.redisTemplate = redisTemplate;
        this.staleSeconds = Math.max(10, staleSeconds);
    }

    @Scheduled(
            fixedDelayString = "${app.recovery.interval-ms:30000}",
            initialDelayString = "${app.recovery.initial-delay-ms:20000}")
    public void scan() {
        try {
            Boolean leader = redisTemplate.opsForValue().setIfAbsent(
                    LEADER_KEY,
                    instanceId,
                    Duration.ofSeconds(25));
            if (!Boolean.TRUE.equals(leader)) {
                return;
            }
            List<ResearchTask> tasks = taskRepository.findByStatusIn(RECOVERABLE);
            LocalDateTime cutoff = TimeUtil.now().minusSeconds(staleSeconds);
            for (ResearchTask task : tasks) {
                if (task.getUpdatedAt() != null && task.getUpdatedAt().isBefore(cutoff)) {
                    orchestrator.recoverAsync(task.getId());
                }
            }
        } catch (Exception ex) {
            log.warn("Task recovery scan failed: {}", ex.getClass().getSimpleName());
        }
    }
}
