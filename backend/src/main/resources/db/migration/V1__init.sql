CREATE TABLE app_user (
    id BIGINT NOT NULL AUTO_INCREMENT,
    username VARCHAR(64) NOT NULL,
    password_hash VARCHAR(100) NOT NULL,
    display_name VARCHAR(100) NOT NULL,
    email VARCHAR(255) NULL,
    user_role VARCHAR(16) NOT NULL,
    enabled TINYINT(1) NOT NULL DEFAULT 1,
    token_version INT NOT NULL DEFAULT 0,
    last_login_at DATETIME(6) NULL,
    created_at DATETIME(6) NOT NULL,
    updated_at DATETIME(6) NOT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uk_app_user_username (username)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE project (
    id VARCHAR(36) NOT NULL,
    owner_id BIGINT NOT NULL,
    title VARCHAR(200) NOT NULL,
    description VARCHAR(1000) NULL,
    created_at DATETIME(6) NOT NULL,
    updated_at DATETIME(6) NOT NULL,
    PRIMARY KEY (id),
    KEY idx_project_owner (owner_id),
    CONSTRAINT fk_project_owner FOREIGN KEY (owner_id) REFERENCES app_user (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE research_task (
    id VARCHAR(36) NOT NULL,
    user_id BIGINT NOT NULL,
    project_id VARCHAR(36) NULL,
    question VARCHAR(4000) NOT NULL,
    keywords_json TEXT NULL,
    options_json TEXT NULL,
    status VARCHAR(32) NOT NULL,
    progress TINYINT UNSIGNED NOT NULL DEFAULT 0,
    current_node VARCHAR(64) NULL,
    current_agent VARCHAR(64) NULL,
    error_message VARCHAR(2000) NULL,
    idempotency_key VARCHAR(128) NULL,
    last_event_seq BIGINT NOT NULL DEFAULT 0,
    created_at DATETIME(6) NOT NULL,
    updated_at DATETIME(6) NOT NULL,
    started_at DATETIME(6) NULL,
    finished_at DATETIME(6) NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uk_task_idempotency (user_id, idempotency_key),
    KEY idx_task_user_created (user_id, created_at),
    KEY idx_task_status (status),
    CONSTRAINT fk_task_user FOREIGN KEY (user_id) REFERENCES app_user (id) ON DELETE CASCADE,
    CONSTRAINT fk_task_project FOREIGN KEY (project_id) REFERENCES project (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE task_run (
    id VARCHAR(36) NOT NULL,
    task_id VARCHAR(36) NOT NULL,
    user_id BIGINT NOT NULL,
    run_id VARCHAR(64) NOT NULL,
    status VARCHAR(32) NOT NULL,
    error_message VARCHAR(2000) NULL,
    created_at DATETIME(6) NOT NULL,
    started_at DATETIME(6) NULL,
    finished_at DATETIME(6) NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uk_task_run_run_id (run_id),
    KEY idx_task_run_task (task_id),
    KEY idx_task_run_user (user_id),
    CONSTRAINT fk_run_task FOREIGN KEY (task_id) REFERENCES research_task (id) ON DELETE CASCADE,
    CONSTRAINT fk_run_user FOREIGN KEY (user_id) REFERENCES app_user (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE task_event (
    id BIGINT NOT NULL AUTO_INCREMENT,
    task_id VARCHAR(36) NOT NULL,
    run_id VARCHAR(64) NOT NULL,
    user_id BIGINT NOT NULL,
    seq BIGINT NOT NULL,
    node VARCHAR(64) NULL,
    agent VARCHAR(64) NULL,
    event_type VARCHAR(64) NOT NULL,
    status VARCHAR(32) NULL,
    payload_json LONGTEXT NOT NULL,
    created_at DATETIME(6) NOT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uk_task_event_run_seq (run_id, seq),
    KEY idx_task_event_task_seq (task_id, seq),
    CONSTRAINT fk_event_task FOREIGN KEY (task_id) REFERENCES research_task (id) ON DELETE CASCADE,
    CONSTRAINT fk_event_user FOREIGN KEY (user_id) REFERENCES app_user (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE task_artifact (
    id VARCHAR(36) NOT NULL,
    task_id VARCHAR(36) NOT NULL,
    user_id BIGINT NOT NULL,
    run_id VARCHAR(64) NULL,
    kind VARCHAR(64) NOT NULL,
    object_key VARCHAR(512) NOT NULL,
    content_type VARCHAR(128) NULL,
    meta_json TEXT NULL,
    created_at DATETIME(6) NOT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uk_task_artifact_kind (task_id, kind),
    KEY idx_task_artifact_user (user_id),
    CONSTRAINT fk_artifact_task FOREIGN KEY (task_id) REFERENCES research_task (id) ON DELETE CASCADE,
    CONSTRAINT fk_artifact_user FOREIGN KEY (user_id) REFERENCES app_user (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE daily_quota (
    user_id BIGINT NOT NULL,
    quota_date DATE NOT NULL,
    used_count INT NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, quota_date),
    CONSTRAINT fk_daily_quota_user FOREIGN KEY (user_id) REFERENCES app_user (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
