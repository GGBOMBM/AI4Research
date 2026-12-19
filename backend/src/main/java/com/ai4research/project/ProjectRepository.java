package com.ai4research.project;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.Optional;

public interface ProjectRepository extends JpaRepository<Project, String> {

    Optional<Project> findFirstByOwnerIdOrderByCreatedAtAsc(Long ownerId);
}
