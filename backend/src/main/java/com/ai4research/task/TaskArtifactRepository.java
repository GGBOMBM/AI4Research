package com.ai4research.task;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.Optional;

public interface TaskArtifactRepository extends JpaRepository<TaskArtifact, String> {

    List<TaskArtifact> findByTaskIdOrderByCreatedAtAsc(String taskId);

    Optional<TaskArtifact> findByTaskIdAndKind(String taskId, String kind);
}
