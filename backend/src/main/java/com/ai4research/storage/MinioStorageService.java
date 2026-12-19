package com.ai4research.storage;

import com.ai4research.common.ApiException;
import com.ai4research.config.AppProperties;
import io.minio.GetObjectArgs;
import io.minio.GetObjectResponse;
import io.minio.MinioClient;
import io.minio.PutObjectArgs;
import io.minio.StatObjectArgs;
import io.minio.errors.ErrorResponseException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;

import java.io.ByteArrayInputStream;
import java.nio.charset.StandardCharsets;

@Service
public class MinioStorageService {

    private static final Logger log = LoggerFactory.getLogger(MinioStorageService.class);

    private final MinioClient minioClient;
    private final AppProperties properties;

    public MinioStorageService(MinioClient minioClient, AppProperties properties) {
        this.minioClient = minioClient;
        this.properties = properties;
    }

    public String downloadText(String objectKey) {
        return new String(downloadBytes(objectKey), StandardCharsets.UTF_8);
    }

    public byte[] downloadBytes(String objectKey) {
        try (GetObjectResponse response = minioClient.getObject(
                GetObjectArgs.builder()
                        .bucket(properties.getMinio().getBucketExports())
                        .object(objectKey)
                        .build())) {
            return response.readAllBytes();
        } catch (Exception ex) {
            log.error("Failed to read artifact {} from MinIO: {}", objectKey, ex.getClass().getSimpleName());
            throw new ApiException(HttpStatus.INTERNAL_SERVER_ERROR, "ARTIFACT_READ_FAILED", "无法读取任务产物");
        }
    }

    public boolean objectExists(String objectKey) {
        try {
            minioClient.statObject(StatObjectArgs.builder()
                    .bucket(properties.getMinio().getBucketExports())
                    .object(objectKey)
                    .build());
            return true;
        } catch (ErrorResponseException ex) {
            return false;
        } catch (Exception ex) {
            log.debug("Could not stat MinIO object {}: {}", objectKey, ex.getClass().getSimpleName());
            return false;
        }
    }

    public void uploadBytes(String objectKey, byte[] content, String contentType) {
        try {
            minioClient.putObject(PutObjectArgs.builder()
                    .bucket(properties.getMinio().getBucketExports())
                    .object(objectKey)
                    .stream(new ByteArrayInputStream(content), content.length, -1)
                    .contentType(contentType)
                    .build());
        } catch (Exception ex) {
            log.warn("Failed to write artifact {} to MinIO: {}", objectKey, ex.getClass().getSimpleName());
            throw new ApiException(HttpStatus.INTERNAL_SERVER_ERROR, "ARTIFACT_WRITE_FAILED", "无法写入任务产物");
        }
    }
}
