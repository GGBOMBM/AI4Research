package com.ai4research.task;

public record TaskCreationOutcome(TaskDtos.CreateTaskResponse response, boolean created) {
}
