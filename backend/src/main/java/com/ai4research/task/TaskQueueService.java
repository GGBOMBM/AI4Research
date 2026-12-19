package com.ai4research.task;

import jakarta.annotation.PostConstruct;
import jakarta.annotation.PreDestroy;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.redis.connection.stream.Consumer;
import org.springframework.data.redis.connection.stream.MapRecord;
import org.springframework.data.redis.connection.stream.ReadOffset;
import org.springframework.data.redis.connection.stream.StreamOffset;
import org.springframework.data.redis.connection.stream.StreamReadOptions;
import org.springframework.data.redis.connection.stream.StreamRecords;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/**
 * Durable Redis Stream dispatch for newly created tasks.
 *
 * <p>Workers on all backend instances share a consumer group. The worker acknowledges a
 * message after handing the task to the local orchestrator; task-level recovery and
 * duplicate event handling cover the rare crash between dispatch and acknowledgement.</p>
 */
@Service
public class TaskQueueService {

    public static final String STREAM = "ai4r:queue:research";
    private static final String GROUP = "ai4r-workers";
    private static final Logger log = LoggerFactory.getLogger(TaskQueueService.class);

    private final StringRedisTemplate redisTemplate;
    private final AgentOrchestrator orchestrator;
    private final String consumerName = "backend-" + UUID.randomUUID();
    private volatile boolean running;
    private volatile boolean groupReady;
    private Thread worker;

    public TaskQueueService(StringRedisTemplate redisTemplate, AgentOrchestrator orchestrator) {
        this.redisTemplate = redisTemplate;
        this.orchestrator = orchestrator;
    }

    @PostConstruct
    public void start() {
        running = true;
        worker = Thread.ofVirtual().name("task-queue-worker").start(this::consumeLoop);
    }

    @PreDestroy
    public void stop() {
        running = false;
        if (worker != null) {
            worker.interrupt();
        }
    }

    /**
     * Enqueues a task. Returns false when Redis is unavailable so the caller can fall back
     * to local dispatch instead of leaving the task stuck.
     */
    public boolean enqueue(String taskId) {
        if (taskId == null || taskId.isBlank()) {
            return false;
        }
        try {
            redisTemplate.opsForStream().add(
                    StreamRecords.newRecord().in(STREAM).ofMap(Map.of("task_id", taskId)));
            log.debug("Enqueued task {}", taskId);
            return true;
        } catch (Exception ex) {
            log.warn("Task queue unavailable for task {}: {}", taskId, ex.getClass().getSimpleName());
            return false;
        }
    }

    private void consumeLoop() {
        while (running && !Thread.currentThread().isInterrupted()) {
            try {
                if (!groupReady) {
                    ensureGroup();
                    if (!groupReady) {
                        sleepQuietly(1500L);
                        continue;
                    }
                }
                List<MapRecord<String, Object, Object>> records = redisTemplate.opsForStream().read(
                        Consumer.from(GROUP, consumerName),
                        StreamReadOptions.empty().count(4).block(Duration.ofSeconds(1)),
                        StreamOffset.create(STREAM, ReadOffset.lastConsumed()));
                if (records == null || records.isEmpty()) {
                    continue;
                }
                for (MapRecord<String, Object, Object> record : records) {
                    String taskId = fieldAsString(record, "task_id");
                    if (taskId != null && !taskId.isBlank()) {
                        orchestrator.startAsync(taskId);
                        log.debug("Dispatched queued task {}", taskId);
                    }
                    redisTemplate.opsForStream().acknowledge(STREAM, GROUP, record.getId());
                }
            } catch (Exception ex) {
                String message = ex.getMessage() == null ? "" : ex.getMessage();
                if (message.contains("NOGROUP")) {
                    groupReady = false;
                }
                log.warn("Task queue worker error: {}", ex.getClass().getSimpleName());
                sleepQuietly(1500L);
            }
        }
    }

    private void ensureGroup() {
        try {
            redisTemplate.opsForStream().createGroup(STREAM, ReadOffset.from("0"), GROUP);
            groupReady = true;
            log.info("Created task queue consumer group on stream {}", STREAM);
        } catch (Exception ex) {
            // An existing group is reported as an error by XGROUP CREATE. Allow the
            // read path to proceed; a genuinely missing group is reported as NOGROUP
            // by XREADGROUP and resets groupReady for another creation attempt.
            groupReady = true;
            log.debug("Task queue group setup returned {}; continuing with read",
                    ex.getClass().getSimpleName());
        }
    }

    private String fieldAsString(MapRecord<String, Object, Object> record, String field) {
        Object value = record.getValue().get(field);
        return value == null ? null : value.toString();
    }

    private void sleepQuietly(long millis) {
        try {
            Thread.sleep(millis);
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
        }
    }
}
