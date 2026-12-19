package com.ai4research.task;

import com.ai4research.storage.MinioStorageService;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.util.Optional;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

@ExtendWith(MockitoExtension.class)
class TaskRetryEventTest {

    @Mock
    private ResearchTaskRepository taskRepository;
    @Mock
    private TaskRunRepository runRepository;
    @Mock
    private TaskEventRepository eventRepository;
    @Mock
    private TaskArtifactRepository artifactRepository;
    @Mock
    private MinioStorageService storageService;
    @Mock
    private ModelUsageService modelUsageService;

    private TaskEventService service;

    @BeforeEach
    void setUp() {
        service = new TaskEventService(
                taskRepository,
                runRepository,
                eventRepository,
                artifactRepository,
                storageService,
                modelUsageService,
                new ObjectMapper());
    }

    @Test
    void runRetriedReopensFailedTaskAndClearsFailureState() {
        ResearchTask task = task("task-1", TaskStatus.FAILED);
        task.setErrorMessage("Agent 服务事件流中断，任务执行未完成");
        task.setProgress(70);
        task.setLastEventSeq(10);
        TaskRun run = run("run-1", "task-1", RunStatus.FAILED);
        when(taskRepository.findById("task-1")).thenReturn(Optional.of(task));
        when(runRepository.findByRunId("run-1")).thenReturn(Optional.of(run));
        when(eventRepository.existsByRunIdAndSeq("run-1", 11)).thenReturn(false);

        TaskEventService.ProcessedEvent processed = service.handleAgentEvent(
                "task-1", "run-1", retryEventJson("task-1", "run-1", 11));

        assertEquals(11, processed.seq());
        assertEquals("run.retried", processed.type());
        assertEquals(TaskStatus.RETRYING, task.getStatus());
        assertNull(task.getErrorMessage());
        assertNull(task.getFinishedAt());
        assertEquals(RunStatus.RUNNING, run.getStatus());
        assertNull(run.getErrorMessage());
        assertNull(run.getFinishedAt());
        verify(eventRepository).save(any(TaskEvent.class));
    }

    @Test
    void runRetriedIsIgnoredForAlreadyCompletedTask() {
        ResearchTask task = task("task-2", TaskStatus.COMPLETED);
        when(eventRepository.existsByRunIdAndSeq("run-2", 11)).thenReturn(false);
        when(taskRepository.findById("task-2")).thenReturn(Optional.of(task));

        TaskEventService.ProcessedEvent processed = service.handleAgentEvent(
                "task-2", "run-2", retryEventJson("task-2", "run-2", 11));

        assertNull(processed);
        assertEquals(TaskStatus.COMPLETED, task.getStatus());
        verify(eventRepository, never()).save(any(TaskEvent.class));
    }

    private ResearchTask task(String id, TaskStatus status) {
        ResearchTask task = new ResearchTask();
        task.setId(id);
        task.setUserId(1L);
        task.setQuestion("Retry test");
        task.setKeywordsJson("[]");
        task.setOptionsJson("{}");
        task.setStatus(status);
        return task;
    }

    private TaskRun run(String runId, String taskId, RunStatus status) {
        TaskRun run = new TaskRun();
        run.setId("run-row-" + runId);
        run.setRunId(runId);
        run.setTaskId(taskId);
        run.setUserId(1L);
        run.setStatus(status);
        return run;
    }

    private String retryEventJson(String taskId, String runId, long seq) {
        return "{\"schema_version\":1,\"run_id\":\"" + runId + "\",\"task_id\":\"" + taskId
                + "\",\"seq\":" + seq
                + ",\"node\":\"run\",\"agent\":\"Orchestrator\",\"type\":\"run.retried\","
                + "\"status\":\"running\",\"data\":{\"task_status\":\"RETRYING\",\"progress\":70}}";
    }
}
