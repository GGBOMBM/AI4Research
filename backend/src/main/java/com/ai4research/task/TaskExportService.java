package com.ai4research.task;

import com.ai4research.common.ApiException;
import com.ai4research.config.AppProperties;
import com.ai4research.storage.MinioStorageService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HexFormat;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.TimeUnit;
import java.util.stream.Stream;

@Service
public class TaskExportService {

    private static final Logger log = LoggerFactory.getLogger(TaskExportService.class);

    private final TaskReviewService reviewService;
    private final MinioStorageService storageService;
    private final AppProperties properties;

    public TaskExportService(TaskReviewService reviewService,
                             MinioStorageService storageService,
                             AppProperties properties) {
        this.reviewService = reviewService;
        this.storageService = storageService;
        this.properties = properties;
    }

    public ExportFile export(Long userId, String taskId, String requestedFormat) {
        String format = requestedFormat == null ? "" : requestedFormat.trim().toLowerCase(Locale.ROOT);
        if (!List.of("md", "docx", "pdf").contains(format)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "UNSUPPORTED_EXPORT_FORMAT", "不支持的导出格式");
        }

        TaskDtos.ReviewResponse review = reviewService.getReview(userId, taskId);
        String markdown = review.reportMarkdown();
        if (markdown == null || markdown.isBlank()) {
            throw new ApiException(HttpStatus.INTERNAL_SERVER_ERROR, "EMPTY_REVIEW", "综述正文为空，无法导出");
        }

        String filename = "ai4research-review-" + taskId + "." + format;
        if ("md".equals(format)) {
            return new ExportFile(
                    markdown.getBytes(StandardCharsets.UTF_8),
                    filename,
                    "text/markdown;charset=UTF-8",
                    false);
        }

        String mediaType = "docx".equals(format)
                ? "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                : "application/pdf";
        String cacheKey = cacheKey(userId, taskId, format, markdown);
        try {
            if (storageService.objectExists(cacheKey)) {
                return new ExportFile(storageService.downloadBytes(cacheKey), filename, mediaType, true);
            }
        } catch (Exception ex) {
            log.warn("Export cache read failed for task {}: {}", taskId, ex.getClass().getSimpleName());
        }

        byte[] content = convertWithPandoc(markdown, format);
        try {
            storageService.uploadBytes(cacheKey, content, mediaType);
        } catch (Exception ex) {
            log.warn("Export cache write failed for task {}: {}", taskId, ex.getClass().getSimpleName());
        }
        return new ExportFile(content, filename, mediaType, false);
    }

    private String cacheKey(Long userId, String taskId, String format, String markdown) {
        AppProperties.Export export = properties.getExport();
        String seed = String.join("|",
                "v1",
                format,
                markdown,
                export.getCacheVersion(),
                export.getPdfEngine(),
                export.getCjkFont(),
                export.getDocxReferenceDoc(),
                export.getPdfHeaderInclude(),
                export.getPdfTemplate());
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            String hash = HexFormat.of().formatHex(
                    digest.digest(seed.getBytes(StandardCharsets.UTF_8))).substring(0, 24);
            return "users/" + userId + "/tasks/" + taskId + "/exports/review-" + hash + "." + format;
        } catch (Exception ex) {
            throw new IllegalStateException("Could not compute export cache key", ex);
        }
    }

    private byte[] convertWithPandoc(String markdown, String targetFormat) {
        AppProperties.Export export = properties.getExport();
        Path workDir = null;
        try {
            workDir = Files.createTempDirectory("ai4research-export-");
            Path input = workDir.resolve("review.md");
            Path output = workDir.resolve("review." + targetFormat);
            Path logFile = workDir.resolve("pandoc.log");
            Files.writeString(input, markdown, StandardCharsets.UTF_8);

            List<String> command = new ArrayList<>();
            command.add(export.getPandocPath());
            command.add("--from=gfm");
            command.add("--to=" + targetFormat);
            if ("docx".equals(targetFormat)
                    && export.getDocxReferenceDoc() != null
                    && !export.getDocxReferenceDoc().isBlank()) {
                command.add("--reference-doc=" + export.getDocxReferenceDoc());
            }
            if ("pdf".equals(targetFormat)) {
                command.add("--pdf-engine=" + export.getPdfEngine());
                if (export.getCjkFont() != null && !export.getCjkFont().isBlank()) {
                    command.add("-V");
                    command.add("CJKmainfont=" + export.getCjkFont());
                }
                if (export.getPdfHeaderInclude() != null && !export.getPdfHeaderInclude().isBlank()) {
                    command.add("--include-in-header=" + export.getPdfHeaderInclude());
                }
                if (export.getPdfTemplate() != null && !export.getPdfTemplate().isBlank()) {
                    command.add("--template=" + export.getPdfTemplate());
                }
                command.add("-V");
                command.add("geometry:margin=2.5cm");
            }
            command.add("-o");
            command.add(output.toString());
            command.add(input.toString());

            ProcessBuilder builder = new ProcessBuilder(command);
            builder.directory(workDir.toFile());
            builder.redirectErrorStream(true);
            builder.redirectOutput(logFile.toFile());

            Process process = builder.start();
            int timeoutSeconds = Math.max(10, export.getTimeoutSeconds());
            boolean finished = process.waitFor(timeoutSeconds, TimeUnit.SECONDS);
            if (!finished) {
                process.destroyForcibly();
                process.waitFor(5, TimeUnit.SECONDS);
                log.error("Pandoc export timed out for target={}", targetFormat);
                throw new ApiException(HttpStatus.GATEWAY_TIMEOUT, "EXPORT_TIMEOUT", "导出文件生成超时，请稍后重试");
            }
            String logText = Files.exists(logFile) ? Files.readString(logFile, StandardCharsets.UTF_8) : "";
            if (process.exitValue() != 0 || !Files.exists(output)) {
                log.error("Pandoc export failed target={} exit={} output={}",
                        targetFormat, process.exitValue(), abbreviate(logText));
                throw new ApiException(HttpStatus.INTERNAL_SERVER_ERROR, "EXPORT_FAILED", "导出文件生成失败，请稍后重试");
            }
            return Files.readAllBytes(output);
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
            throw new ApiException(HttpStatus.INTERNAL_SERVER_ERROR, "EXPORT_FAILED", "导出文件生成失败，请稍后重试");
        } catch (IOException ex) {
            log.warn("Pandoc export engine unavailable target={} error={}", targetFormat, ex.getClass().getSimpleName());
            throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "EXPORT_ENGINE_UNAVAILABLE", "导出引擎不可用，请联系管理员");
        } finally {
            if (workDir != null) {
                cleanup(workDir);
            }
        }
    }

    private void cleanup(Path directory) {
        try (Stream<Path> paths = Files.walk(directory)) {
            paths.sorted(Comparator.reverseOrder()).forEach(path -> {
                try {
                    Files.deleteIfExists(path);
                } catch (IOException ignored) {
                    // Best-effort cleanup of temporary export files.
                }
            });
        } catch (IOException ignored) {
            // Best-effort cleanup of temporary export files.
        }
    }

    private String abbreviate(String value) {
        if (value == null) {
            return "";
        }
        String cleaned = value.replace('\n', ' ').replace('\r', ' ').trim();
        return cleaned.length() > 800 ? cleaned.substring(0, 800) : cleaned;
    }

    public record ExportFile(byte[] content, String filename, String mediaType, boolean cached) {
    }
}
