package com.ai4research.task;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.Optional;

public interface TaskRunRepository extends JpaRepository<TaskRun, String> {

    Optional<TaskRun> findFirstByTaskIdOrderByCreatedAtDesc(String taskId);

    Optional<TaskRun> findByRunId(String runId);
}
