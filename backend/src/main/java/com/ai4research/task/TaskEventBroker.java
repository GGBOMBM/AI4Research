package com.ai4research.task;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.http.MediaType;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import java.io.IOException;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;

/**
 * Fan-out for task SSE subscribers.
 *
 * <p>Events are delivered to local subscribers and published through Redis pub/sub so
 * SSE clients connected to another backend instance receive live updates. Persistent
 * replay still lives in {@code task_event}; Redis is only the low-latency transport.</p>
 */
@Component
public class TaskEventBroker {

    public static final String CHANNEL = "ai4r:task-events";

    private static final Logger log = LoggerFactory.getLogger(TaskEventBroker.class);

    private final Map<String, List<SseEmitter>> emitters = new ConcurrentHashMap<>();
    private final Map<String, Object> locks = new ConcurrentHashMap<>();
    private final ObjectMapper objectMapper;
    private final StringRedisTemplate redisTemplate;
    private final String instanceId = UUID.randomUUID().toString();

    public TaskEventBroker(ObjectMapper objectMapper, StringRedisTemplate redisTemplate) {
        this.objectMapper = objectMapper;
        this.redisTemplate = redisTemplate;
    }

    public Object lockFor(String taskId) {
        return locks.computeIfAbsent(taskId, key -> new Object());
    }

    public void register(String taskId, SseEmitter emitter) {
        emitters.computeIfAbsent(taskId, key -> new CopyOnWriteArrayList<>()).add(emitter);
    }

    public void remove(String taskId, SseEmitter emitter) {
        List<SseEmitter> list = emitters.get(taskId);
        if (list == null) {
            return;
        }
        list.remove(emitter);
        if (list.isEmpty()) {
            emitters.remove(taskId, list);
        }
    }

    public void publish(String taskId, TaskEventService.ProcessedEvent event) {
        deliverLocal(taskId, event.rawJson(), event.type());
        publishRedis(taskId, event.rawJson());
        if ("run.completed".equals(event.type())
                || "run.failed".equals(event.type())
                || "run.cancelled".equals(event.type())) {
            log.debug("Published terminal task event {} for task {}", event.type(), taskId);
        }
    }

    /**
     * Delivers an event received from another backend instance. The originating instance
     * has already delivered it locally.
     */
    public void deliverRemote(String taskId, String rawJson) {
        String type;
        try {
            JsonNode node = objectMapper.readTree(rawJson);
            type = node.path("type").asText();
        } catch (Exception ex) {
            log.warn("Ignoring malformed remote task event for task {}", taskId);
            return;
        }
        deliverLocal(taskId, rawJson, type);
    }

    public String instanceId() {
        return instanceId;
    }

    private void deliverLocal(String taskId, String rawJson, String type) {
        Object lock = lockFor(taskId);
        synchronized (lock) {
            List<SseEmitter> list = emitters.get(taskId);
            if (list == null || list.isEmpty()) {
                return;
            }
            boolean terminal = isTerminal(type);
            for (SseEmitter emitter : list) {
                send(emitter, sequenceOf(rawJson), rawJson, taskId);
            }
            if (terminal) {
                for (SseEmitter emitter : list) {
                    try {
                        emitter.complete();
                    } catch (Exception ignored) {
                        // The client may have already closed the stream.
                    }
                }
                emitters.remove(taskId, list);
            }
        }
    }

    private void publishRedis(String taskId, String rawJson) {
        try {
            Envelope envelope = new Envelope(instanceId, taskId, rawJson);
            redisTemplate.convertAndSend(CHANNEL, objectMapper.writeValueAsString(envelope));
        } catch (Exception ex) {
            log.warn("Redis task-event publish failed for task {}: {}", taskId, ex.getClass().getSimpleName());
        }
    }

    private long sequenceOf(String rawJson) {
        try {
            return objectMapper.readTree(rawJson).path("seq").asLong(0L);
        } catch (Exception ex) {
            return 0L;
        }
    }

    public boolean sendReplay(SseEmitter emitter, TaskEvent event, String taskId) {
        return send(emitter, event.getSeq(), event.getPayloadJson(), taskId);
    }

    @Scheduled(fixedDelayString = "15000")
    public void heartbeat() {
        for (Map.Entry<String, List<SseEmitter>> entry : emitters.entrySet()) {
            String taskId = entry.getKey();
            Object lock = lockFor(taskId);
            synchronized (lock) {
                List<SseEmitter> list = emitters.get(taskId);
                if (list == null || list.isEmpty()) {
                    continue;
                }
                for (SseEmitter emitter : list) {
                    try {
                        emitter.send(SseEmitter.event().comment("keep-alive"));
                    } catch (Exception ex) {
                        remove(taskId, emitter);
                        try {
                            emitter.completeWithError(ex);
                        } catch (Exception ignored) {
                            // Ignore cleanup failures.
                        }
                    }
                }
            }
        }
    }

    private boolean send(SseEmitter emitter, long seq, String rawJson, String taskId) {
        try {
            JsonNode payload = objectMapper.readTree(rawJson);
            emitter.send(SseEmitter.event()
                    .id(Long.toString(seq))
                    .data(payload, MediaType.APPLICATION_JSON));
            return true;
        } catch (IOException ex) {
            log.debug("SSE send failed for task {}: {}", taskId, ex.getClass().getSimpleName());
            remove(taskId, emitter);
            try {
                emitter.completeWithError(ex);
            } catch (Exception ignored) {
                // Ignore cleanup failures.
            }
            return false;
        } catch (Exception ex) {
            log.warn("Unexpected SSE send failure for task {}: {}", taskId, ex.getClass().getSimpleName());
            remove(taskId, emitter);
            try {
                emitter.completeWithError(ex);
            } catch (Exception ignored) {
                // Ignore cleanup failures.
            }
            return false;
        }
    }

    private boolean isTerminal(String type) {
        return "run.completed".equals(type) || "run.failed".equals(type) || "run.cancelled".equals(type);
    }

    public record Envelope(String origin, String taskId, String rawJson) {
    }
}
