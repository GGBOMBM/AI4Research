package com.ai4research.task;

import com.ai4research.auth.UserPrincipal;
import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/tasks")
public class TaskExportController {

    private final TaskExportService exportService;

    public TaskExportController(TaskExportService exportService) {
        this.exportService = exportService;
    }

    @GetMapping("/{id}/exports/{format}")
    public ResponseEntity<byte[]> export(
            @AuthenticationPrincipal UserPrincipal principal,
            @PathVariable String id,
            @PathVariable String format) {
        TaskExportService.ExportFile file = exportService.export(principal.id(), id, format);
        MediaType mediaType = MediaType.parseMediaType(file.mediaType());
        return ResponseEntity.ok()
                .contentType(mediaType)
                .contentLength(file.content().length)
                .header(
                        HttpHeaders.CONTENT_DISPOSITION,
                        ContentDisposition.attachment().filename(file.filename()).build().toString())
                .header("X-Export-Cache", file.cached() ? "HIT" : "MISS")
                .body(file.content());
    }
}
