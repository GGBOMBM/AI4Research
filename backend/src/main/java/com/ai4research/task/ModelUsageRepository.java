package com.ai4research.task;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.Optional;

public interface ModelUsageRepository extends JpaRepository<ModelUsage, Long> {

    List<ModelUsage> findByTaskIdAndUserIdOrderByIdAsc(String taskId, Long userId);

    Optional<ModelUsage> findByTaskIdAndKindAndNode(String taskId, String kind, String node);
}
