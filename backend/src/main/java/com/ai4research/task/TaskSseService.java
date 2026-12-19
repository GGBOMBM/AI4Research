package com.ai4research.task;

import com.ai4research.common.ApiException;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import java.util.ArrayList;
import java.util.List;

@Service
public class TaskSseService {

    private final ResearchTaskRepository taskRepository;
    private final TaskRunRepository runRepository;
    private final TaskEventRepository eventRepository;
    private final TaskEventBroker broker;

    public TaskSseService(ResearchTaskRepository taskRepository,
                          TaskRunRepository runRepository,
                          TaskEventRepository eventRepository,
                          TaskEventBroker broker) {
        this.taskRepository = taskRepository;
        this.runRepository = runRepository;
        this.eventRepository = eventRepository;
        this.broker = broker;
    }

    public SseEmitter connect(String taskId, Long userId, long lastEventId) {
        ResearchTask task = taskRepository.findByIdAndUserId(taskId, userId)
                .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "TASK_NOT_FOUND", "任务不存在"));

        SseEmitter emitter = new SseEmitter(3_600_000L);
        emitter.onCompletion(() -> broker.remove(taskId, emitter));
        emitter.onTimeout(() -> {
            broker.remove(taskId, emitter);
            try {
                emitter.complete();
            } catch (Exception ignored) {
                // Ignore cleanup failures.
            }
        });
        emitter.onError(ex -> broker.remove(taskId, emitter));

        Object lock = broker.lockFor(taskId);
        synchronized (lock) {
            ResearchTask freshTask = taskRepository.findByIdAndUserId(taskId, userId).orElse(task);
            TaskRun run = runRepository.findFirstByTaskIdOrderByCreatedAtDesc(taskId).orElse(null);
            long retriedAfter = run == null
                    ? 0L
                    : eventRepository
                            .findFirstByRunIdAndEventTypeOrderBySeqDesc(run.getRunId(), "run.retried")
                            .map(TaskEvent::getSeq)
                            .orElse(0L);
            List<TaskEvent> events = run == null
                    ? List.of()
                    : eventRepository.findByRunIdAndSeqGreaterThanOrderBySeqAsc(
                            run.getRunId(), Math.max(0L, lastEventId));
            List<TaskEvent> replayEvents = new ArrayList<>();
            for (TaskEvent event : events) {
                if (isStaleTerminal(event, retriedAfter, freshTask.getStatus())) {
                    continue;
                }
                replayEvents.add(event);
            }

            boolean replayFailed = false;
            for (TaskEvent event : replayEvents) {
                if (!broker.sendReplay(emitter, event, taskId)) {
                    replayFailed = true;
                    break;
                }
            }

            boolean terminal = freshTask.getStatus().isTerminal()
                    || replayEvents.stream().anyMatch(this::isTerminal);
            if (replayFailed) {
                try {
                    emitter.complete();
                } catch (Exception ignored) {
                    // Ignore cleanup failures.
                }
            } else if (terminal) {
                try {
                    emitter.complete();
                } catch (Exception ignored) {
                    // Ignore cleanup failures.
                }
            } else {
                broker.register(taskId, emitter);
            }
        }
        return emitter;
    }

    private boolean isStaleTerminal(TaskEvent event, long retriedAfter, TaskStatus taskStatus) {
        if (!isTerminal(event)) {
            return false;
        }
        if (retriedAfter > 0) {
            return event.getSeq() < retriedAfter;
        }
        return taskStatus == TaskStatus.RETRYING;
    }

    private boolean isTerminal(TaskEvent event) {
        return "run.completed".equals(event.getEventType())
                || "run.failed".equals(event.getEventType())
                || "run.cancelled".equals(event.getEventType());
    }
}
