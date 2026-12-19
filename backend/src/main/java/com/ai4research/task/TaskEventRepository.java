package com.ai4research.task;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.Optional;

public interface TaskEventRepository extends JpaRepository<TaskEvent, Long> {

    List<TaskEvent> findByRunIdAndSeqGreaterThanOrderBySeqAsc(String runId, long seq);

    boolean existsByRunIdAndSeq(String runId, long seq);

    Optional<TaskEvent> findFirstByRunIdOrderBySeqDesc(String runId);

    Optional<TaskEvent> findFirstByRunIdAndEventTypeOrderBySeqDesc(String runId, String eventType);
}
