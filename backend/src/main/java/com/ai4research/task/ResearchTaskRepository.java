package com.ai4research.task;

import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.Collection;
import java.util.List;
import java.util.Optional;

public interface ResearchTaskRepository extends JpaRepository<ResearchTask, String> {

    List<ResearchTask> findByStatusIn(Collection<TaskStatus> statuses);

    Optional<ResearchTask> findByIdAndUserId(String id, Long userId);

    Optional<ResearchTask> findByUserIdAndIdempotencyKey(Long userId, String idempotencyKey);

    Page<ResearchTask> findByUserIdOrderByCreatedAtDesc(Long userId, Pageable pageable);
}
