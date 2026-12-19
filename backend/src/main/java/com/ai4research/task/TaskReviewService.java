package com.ai4research.task;

import com.ai4research.common.ApiException;
import com.ai4research.storage.MinioStorageService;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class TaskReviewService {

    private static final String REVIEW_KIND = "review_md";
    private static final String RESULT_KIND = "result_json";

    private final ResearchTaskRepository taskRepository;
    private final TaskArtifactRepository artifactRepository;
    private final MinioStorageService storageService;
    private final ObjectMapper objectMapper;

    public TaskReviewService(ResearchTaskRepository taskRepository,
                             TaskArtifactRepository artifactRepository,
                             MinioStorageService storageService,
                             ObjectMapper objectMapper) {
        this.taskRepository = taskRepository;
        this.artifactRepository = artifactRepository;
        this.storageService = storageService;
        this.objectMapper = objectMapper;
    }

    @Transactional(readOnly = true)
    public TaskDtos.ReviewResponse getReview(Long userId, String taskId) {
        ResearchTask task = taskRepository.findByIdAndUserId(taskId, userId)
                .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "TASK_NOT_FOUND", "任务不存在"));
        if (task.getStatus() != TaskStatus.COMPLETED) {
            throw new ApiException(HttpStatus.CONFLICT, "REVIEW_NOT_READY", "综述尚未完成");
        }

        TaskArtifact reviewArtifact = artifactRepository.findByTaskIdAndKind(taskId, REVIEW_KIND)
                .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "ARTIFACT_NOT_FOUND", "综述文件不存在"));
        TaskArtifact resultArtifact = artifactRepository.findByTaskIdAndKind(taskId, RESULT_KIND)
                .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "ARTIFACT_NOT_FOUND", "综述引用信息不存在"));

        String prefix = "users/" + userId + "/tasks/" + taskId + "/";
        validateScope(reviewArtifact.getObjectKey(), prefix);
        validateScope(resultArtifact.getObjectKey(), prefix);

        String reportMarkdown = ReferenceListFormatter.normalize(
                storageService.downloadText(reviewArtifact.getObjectKey()));
        String resultJson = storageService.downloadText(resultArtifact.getObjectKey());
        JsonNode result;
        try {
            result = objectMapper.readTree(resultJson);
        } catch (Exception ex) {
            throw new ApiException(HttpStatus.INTERNAL_SERVER_ERROR, "INVALID_ARTIFACT", "综述引用信息格式不正确");
        }
        return new TaskDtos.ReviewResponse(reportMarkdown, result);
    }

    private void validateScope(String objectKey, String expectedPrefix) {
        if (objectKey == null || !objectKey.startsWith(expectedPrefix)) {
            throw new ApiException(HttpStatus.FORBIDDEN, "ARTIFACT_SCOPE_VIOLATION", "任务产物不属于当前用户");
        }
    }
}
