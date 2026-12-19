package com.ai4research.agent;

import com.ai4research.config.AppProperties;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.Consumer;
import java.util.stream.Stream;

@Component
public class AgentClient {

    private static final Logger log = LoggerFactory.getLogger(AgentClient.class);

    private final AppProperties properties;
    private final ObjectMapper objectMapper;
    private final HttpClient httpClient;
    private final List<String> baseUrls;
    private final AtomicInteger nextBaseIndex = new AtomicInteger();

    public AgentClient(AppProperties properties, ObjectMapper objectMapper) {
        this.properties = properties;
        this.objectMapper = objectMapper;
        this.httpClient = HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(10))
                .version(HttpClient.Version.HTTP_1_1)
                .build();
        List<String> configured = new ArrayList<>(parseBaseUrls(properties.getAgent().getBaseUrls()));
        if (configured.isEmpty()) {
            configured.addAll(parseBaseUrls(properties.getAgent().getBaseUrl()));
        }
        if (configured.isEmpty()) {
            configured.add("http://localhost:8000");
        }
        this.baseUrls = List.copyOf(configured);
    }

    public List<String> getBaseUrls() {
        return baseUrls;
    }

    public AgentDtos.StartRunResponse startRun(AgentDtos.StartRunRequest request) {
        AgentClientException last = null;
        for (int attempt = 0; attempt < baseUrls.size(); attempt++) {
            String baseUrl = nextBaseUrl();
            try {
                return startRunAt(baseUrl, request);
            } catch (AgentClientException ex) {
                last = ex;
                log.debug("Agent start failed on {}: {}", baseUrl, ex.getMessage());
            }
        }
        throw last != null ? last : new AgentClientException("No Agent instance is configured");
    }

    private AgentDtos.StartRunResponse startRunAt(String baseUrl, AgentDtos.StartRunRequest request) {
        try {
            String body = objectMapper.writeValueAsString(request);
            HttpRequest httpRequest = HttpRequest.newBuilder(URI.create(baseUrl + "/internal/runs"))
                    .timeout(Duration.ofSeconds(Math.max(5, properties.getAgent().getStartTimeoutSeconds())))
                    .header("Content-Type", "application/json")
                    .header("Accept", "application/json")
                    .header("X-Internal-Token", properties.getAgent().getInternalToken())
                    .POST(HttpRequest.BodyPublishers.ofString(body))
                    .build();
            HttpResponse<String> response = httpClient.send(httpRequest, HttpResponse.BodyHandlers.ofString());
            if (response.statusCode() < 200 || response.statusCode() >= 300) {
                throw new AgentClientException(
                        "Agent start failed with HTTP " + response.statusCode(),
                        response.statusCode());
            }
            AgentDtos.StartRunResponse parsed = objectMapper.readValue(
                    response.body(),
                    AgentDtos.StartRunResponse.class);
            log.info("Started Agent run {} for task {} on {}", parsed.runId(), request.taskId(), baseUrl);
            return parsed;
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
            throw new AgentClientException("Agent start interrupted", ex);
        } catch (IOException ex) {
            throw new AgentClientException("Agent start failed: " + ex.getClass().getSimpleName(), ex);
        }
    }

    public AgentDtos.StartRunResponse resumeRun(String runId, String outline) {
        try {
            String body = objectMapper.writeValueAsString(new AgentDtos.ResumeRunRequest(outline));
            return postRunAction(runId, "resume", body);
        } catch (IOException ex) {
            throw new AgentClientException("Agent resume request serialization failed", ex);
        }
    }

    public AgentDtos.StartRunResponse cancelRun(String runId) {
        return postRunAction(runId, "cancel", null);
    }

    public AgentDtos.StartRunResponse retryRun(String runId) {
        return postRunAction(runId, "retry", null);
    }

    private AgentDtos.StartRunResponse postRunAction(String runId, String action, String jsonBody) {
        AgentClientException last = null;
        for (int attempt = 0; attempt < baseUrls.size(); attempt++) {
            String baseUrl = nextBaseUrl();
            try {
                return postRunActionAt(baseUrl, runId, action, jsonBody);
            } catch (AgentClientException ex) {
                last = ex;
                log.debug("Agent {} failed on {}: {}", action, baseUrl, ex.getMessage());
            }
        }
        throw last != null ? last : new AgentClientException("No Agent instance is configured");
    }

    private AgentDtos.StartRunResponse postRunActionAt(
            String baseUrl,
            String runId,
            String action,
            String jsonBody) {
        try {
            HttpRequest.Builder builder = HttpRequest.newBuilder(
                            URI.create(baseUrl + "/internal/runs/" + runId + "/" + action))
                    .timeout(Duration.ofSeconds(Math.max(5, properties.getAgent().getStartTimeoutSeconds())))
                    .header("Accept", "application/json")
                    .header("X-Internal-Token", properties.getAgent().getInternalToken());
            if (jsonBody != null) {
                builder.header("Content-Type", "application/json")
                        .POST(HttpRequest.BodyPublishers.ofString(jsonBody));
            } else {
                builder.method("POST", HttpRequest.BodyPublishers.noBody());
            }
            HttpResponse<String> response = httpClient.send(builder.build(), HttpResponse.BodyHandlers.ofString());
            if (response.statusCode() < 200 || response.statusCode() >= 300) {
                throw new AgentClientException(
                        "Agent " + action + " failed with HTTP " + response.statusCode(),
                        response.statusCode());
            }
            AgentDtos.StartRunResponse parsed = objectMapper.readValue(
                    response.body(),
                    AgentDtos.StartRunResponse.class);
            log.info("Agent {} for run {} succeeded on {}", action, runId, baseUrl);
            return parsed;
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
            throw new AgentClientException("Agent " + action + " interrupted", ex);
        } catch (IOException ex) {
            throw new AgentClientException("Agent " + action + " failed: " + ex.getClass().getSimpleName(), ex);
        }
    }

    /**
     * Connects to the internal SSE stream and forwards each JSON data frame to the consumer.
     * Tries each configured Agent instance in order if a connection cannot be established.
     * This method blocks until the stream closes or the consumer throws.
     */
    public void streamEvents(String runId, long lastEventId, Consumer<String> onData) {
        AgentClientException last = null;
        for (int attempt = 0; attempt < baseUrls.size(); attempt++) {
            String baseUrl = nextBaseUrl();
            try {
                streamEventsAt(baseUrl, runId, lastEventId, onData);
                return;
            } catch (AgentClientException ex) {
                last = ex;
                log.debug("Agent event stream failed on {}: {}", baseUrl, ex.getMessage());
            }
        }
        throw last != null ? last : new AgentClientException("No Agent instance is configured");
    }

    private void streamEventsAt(
            String baseUrl,
            String runId,
            long lastEventId,
            Consumer<String> onData) {
        HttpRequest httpRequest = HttpRequest.newBuilder(
                        URI.create(baseUrl + "/internal/runs/" + runId + "/events"))
                .header("Accept", "text/event-stream")
                .header("X-Internal-Token", properties.getAgent().getInternalToken())
                .header("Last-Event-ID", Long.toString(lastEventId))
                .GET()
                .build();

        try {
            HttpResponse<Stream<String>> response = httpClient.send(httpRequest, HttpResponse.BodyHandlers.ofLines());
            try (Stream<String> lines = response.body()) {
                if (response.statusCode() < 200 || response.statusCode() >= 300) {
                    throw new AgentClientException(
                            "Agent event stream failed with HTTP " + response.statusCode(),
                            response.statusCode());
                }
                log.info("Streaming Agent events for run {} from {}", runId, baseUrl);
                StringBuilder data = new StringBuilder();
                Iterator<String> iterator = lines.iterator();
                while (iterator.hasNext()) {
                    String line = iterator.next();
                    if (line.isEmpty()) {
                        if (!data.isEmpty()) {
                            onData.accept(data.toString());
                            data.setLength(0);
                        }
                        continue;
                    }
                    if (line.startsWith(":")) {
                        continue;
                    }
                    if (line.startsWith("data:")) {
                        String value = line.substring(5);
                        if (value.startsWith(" ")) {
                            value = value.substring(1);
                        }
                        if (!data.isEmpty()) {
                            data.append('\n');
                        }
                        data.append(value);
                    }
                }
                if (!data.isEmpty()) {
                    onData.accept(data.toString());
                }
            }
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
            throw new AgentClientException("Agent event stream interrupted", ex);
        } catch (IOException ex) {
            throw new AgentClientException("Agent event stream failed: " + ex.getClass().getSimpleName(), ex);
        }
    }

    private String nextBaseUrl() {
        int index = Math.floorMod(nextBaseIndex.getAndIncrement(), baseUrls.size());
        return baseUrls.get(index);
    }

    private static List<String> parseBaseUrls(String configured) {
        LinkedHashSet<String> urls = new LinkedHashSet<>();
        if (configured == null) {
            return List.of();
        }
        for (String part : configured.split(",")) {
            String url = part.trim();
            while (url.endsWith("/")) {
                url = url.substring(0, url.length() - 1);
            }
            if (!url.isBlank()) {
                urls.add(url);
            }
        }
        return List.copyOf(urls);
    }

    public static class AgentClientException extends RuntimeException {
        private final Integer httpStatus;

        public AgentClientException(String message) {
            super(message);
            this.httpStatus = null;
        }

        public AgentClientException(String message, Throwable cause) {
            super(message, cause);
            this.httpStatus = null;
        }

        public AgentClientException(String message, int httpStatus) {
            super(message);
            this.httpStatus = httpStatus;
        }

        public Integer getHttpStatus() {
            return httpStatus;
        }
    }
}
