package com.ai4research.task;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.redis.connection.Message;
import org.springframework.data.redis.connection.MessageListener;
import org.springframework.stereotype.Component;

import java.nio.charset.StandardCharsets;

/**
 * Receives task events published by other backend instances and forwards them to
 * local SSE subscribers. Messages from this instance are ignored because they were
 * already delivered locally.
 */
@Component
public class RedisTaskEventBridge implements MessageListener {

    private static final Logger log = LoggerFactory.getLogger(RedisTaskEventBridge.class);

    private final TaskEventBroker broker;
    private final ObjectMapper objectMapper;

    public RedisTaskEventBridge(TaskEventBroker broker, ObjectMapper objectMapper) {
        this.broker = broker;
        this.objectMapper = objectMapper;
    }

    @Override
    public void onMessage(Message message, byte[] pattern) {
        try {
            String body = new String(message.getBody(), StandardCharsets.UTF_8);
            TaskEventBroker.Envelope envelope = objectMapper.readValue(body, TaskEventBroker.Envelope.class);
            if (envelope.taskId() == null || envelope.rawJson() == null) {
                return;
            }
            if (broker.instanceId().equals(envelope.origin())) {
                return;
            }
            broker.deliverRemote(envelope.taskId(), envelope.rawJson());
        } catch (Exception ex) {
            log.warn("Ignoring malformed Redis task-event message");
        }
    }
}
