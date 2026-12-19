CREATE TABLE model_usage (
    id BIGINT NOT NULL AUTO_INCREMENT,
    task_id VARCHAR(36) NOT NULL,
    user_id BIGINT NOT NULL,
    run_id VARCHAR(64) NULL,
    node VARCHAR(64) NOT NULL,
    kind VARCHAR(32) NOT NULL DEFAULT 'chat',
    model VARCHAR(128) NULL,
    prompt_tokens BIGINT NOT NULL DEFAULT 0,
    completion_tokens BIGINT NOT NULL DEFAULT 0,
    total_tokens BIGINT NOT NULL DEFAULT 0,
    usage_json LONGTEXT NULL,
    created_at DATETIME(6) NOT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uk_model_usage_task_kind_node (task_id, kind, node),
    KEY idx_model_usage_user_task (user_id, task_id),
    CONSTRAINT fk_model_usage_task FOREIGN KEY (task_id) REFERENCES research_task (id) ON DELETE CASCADE,
    CONSTRAINT fk_model_usage_user FOREIGN KEY (user_id) REFERENCES app_user (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
