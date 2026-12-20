package com.ai4research.task;

import com.ai4research.common.ApiException;
import com.ai4research.project.Project;
import com.ai4research.project.ProjectRepository;
import com.ai4research.quota.DailyQuotaService;
import com.ai4research.quota.QuotaResponse;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.http.HttpStatus;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class TaskRerunTest {

    @Test
    void rerunCopiesInputsIntoANewPendingTaskAndConsumesQuota() throws Exception {
        ResearchTaskRepository taskRepository = mock(ResearchTaskRepository.class);
        TaskRunRepository runRepository = mock(TaskRunRepository.class);
        ProjectRepository projectRepository = mock(ProjectRepository.class);
        DailyQuotaService quotaService = mock(DailyQuotaService.class);
        ObjectMapper objectMapper = new ObjectMapper();
        TaskService service = new TaskService(
                taskRepository, runRepository, projectRepository, quotaService, objectMapper);

        ResearchTask source = new ResearchTask();
        source.setId("old-task");
        source.setUserId(7L);
        source.setQuestion("How does RAG work?");
        source.setKeywordsJson("[\"rag\"]");
        source.setOptionsJson("{\"reference_count\":10}");
        source.setStatus(TaskStatus.CANCELLED);
        when(taskRepository.findByIdAndUserId("old-task", 7L)).thenReturn(Optional.of(source));
        Project project = mock(Project.class);
        when(project.getId()).thenReturn("project-1");
        when(projectRepository.findFirstByOwnerIdOrderByCreatedAtAsc(7L))
                .thenReturn(Optional.of(project));
        when(quotaService.tryConsume(7L)).thenReturn(true);
        when(quotaService.snapshot(7L)).thenReturn(new QuotaResponse(
                3, 1, 2, LocalDate.now(), LocalDate.now().plusDays(1).atStartOfDay()));

        TaskCreationOutcome outcome = service.rerunCancelledTask(7L, "old-task", null);

        ArgumentCaptor<ResearchTask> taskCaptor = ArgumentCaptor.forClass(ResearchTask.class);
        verify(taskRepository).saveAndFlush(taskCaptor.capture());
        verify(quotaService).tryConsume(7L);
        ResearchTask created = taskCaptor.getValue();
        assertNotEquals("old-task", created.getId());
        assertEquals(TaskStatus.PENDING, created.getStatus());
        assertEquals("How does RAG work?", created.getQuestion());
        assertEquals(List.of("rag"), objectMapper.readValue(
                created.getKeywordsJson(), new TypeReference<List<String>>() {}));
        Map<String, Object> options = objectMapper.readValue(
                created.getOptionsJson(), new TypeReference<Map<String, Object>>() {});
        assertEquals(10, options.get("reference_count"));
        assertEquals(TaskStatus.PENDING, outcome.response().task().status());
    }

    @Test
    void rerunRejectsNonCancelledSource() {
        ResearchTaskRepository taskRepository = mock(ResearchTaskRepository.class);
        TaskRunRepository runRepository = mock(TaskRunRepository.class);
        ProjectRepository projectRepository = mock(ProjectRepository.class);
        DailyQuotaService quotaService = mock(DailyQuotaService.class);
        TaskService service = new TaskService(
                taskRepository,
                runRepository,
                projectRepository,
                quotaService,
                new ObjectMapper());
        ResearchTask source = new ResearchTask();
        source.setStatus(TaskStatus.COMPLETED);
        when(taskRepository.findByIdAndUserId("done", 7L)).thenReturn(Optional.of(source));

        ApiException error = assertThrows(
                ApiException.class,
                () -> service.rerunCancelledTask(7L, "done", null));

        assertEquals(HttpStatus.BAD_REQUEST, error.getStatus());
        assertEquals("TASK_NOT_CANCELLED", error.getCode());
        verify(quotaService, never()).tryConsume(anyLong());
        verify(taskRepository, never()).saveAndFlush(any());
        assertFalse(error.getMessage().isBlank());
    }
}
