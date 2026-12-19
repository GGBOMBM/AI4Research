package com.ai4research.task;

public enum TaskStatus {
    PENDING,
    PLANNING,
    SEARCHING,
    READING,
    OUTLINING,
    AWAITING_CONFIRM,
    WRITING,
    VERIFYING,
    COMPLETED,
    FAILED,
    RETRYING,
    CANCELLED;

    public boolean isTerminal() {
        return this == COMPLETED || this == FAILED || this == CANCELLED;
    }
}
