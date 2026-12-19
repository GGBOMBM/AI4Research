package com.ai4research.agent;

import com.ai4research.config.AppProperties;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.Test;

import java.io.IOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

class AgentClientTest {

    @Test
    void retryFailsOverToTheOwnerInstance() throws IOException {
        AtomicInteger firstCalls = new AtomicInteger();
        AtomicInteger secondCalls = new AtomicInteger();
        HttpServer first = server("/internal/runs/run-1/retry", 409, "", firstCalls);
        HttpServer second = server(
                "/internal/runs/run-1/retry",
                200,
                "{\"run_id\":\"run-1\",\"task_id\":\"task-1\",\"status\":\"RUNNING\"}",
                secondCalls);
        first.start();
        second.start();
        try {
            AgentClient client = client(serverUrl(first), serverUrl(second));
            AgentDtos.StartRunResponse response = client.retryRun("run-1");

            assertEquals("RUNNING", response.status());
            assertEquals(1, firstCalls.get());
            assertEquals(1, secondCalls.get());
        } finally {
            first.stop(0);
            second.stop(0);
        }
    }

    @Test
    void cancelFailsOverToTheOwnerInstance() throws IOException {
        AtomicInteger firstCalls = new AtomicInteger();
        AtomicInteger secondCalls = new AtomicInteger();
        HttpServer first = server("/internal/runs/run-1/cancel", 409, "", firstCalls);
        HttpServer second = server(
                "/internal/runs/run-1/cancel",
                200,
                "{\"run_id\":\"run-1\",\"task_id\":\"task-1\",\"status\":\"CANCELLED\"}",
                secondCalls);
        first.start();
        second.start();
        try {
            AgentClient client = client(serverUrl(first), serverUrl(second));
            AgentDtos.StartRunResponse response = client.cancelRun("run-1");

            assertEquals("CANCELLED", response.status());
            assertEquals(1, firstCalls.get());
            assertEquals(1, secondCalls.get());
        } finally {
            first.stop(0);
            second.stop(0);
        }
    }

    @Test
    void eventStreamFailsOverWhenFirstInstanceIsUnavailable() throws IOException {
        AtomicInteger firstCalls = new AtomicInteger();
        AtomicInteger secondCalls = new AtomicInteger();
        HttpServer first = server("/internal/runs/run-1/events", 503, "", firstCalls);
        HttpServer second = server(
                "/internal/runs/run-1/events",
                200,
                "data: {\"seq\":1,\"type\":\"run.started\"}\n\n",
                secondCalls);
        first.start();
        second.start();
        try {
            AgentClient client = client(serverUrl(first), serverUrl(second));
            java.util.List<String> frames = new java.util.ArrayList<>();
            client.streamEvents("run-1", 0L, frames::add);

            assertEquals(java.util.List.of("{\"seq\":1,\"type\":\"run.started\"}"), frames);
            assertEquals(1, firstCalls.get());
            assertEquals(1, secondCalls.get());
        } finally {
            first.stop(0);
            second.stop(0);
        }
    }

    @Test
    void startRunFallsBackWhenFirstInstanceIsUnavailable() throws IOException {
        AtomicInteger firstCalls = new AtomicInteger();
        AtomicInteger secondCalls = new AtomicInteger();
        HttpServer first = server("/internal/runs", 503, "", firstCalls);
        HttpServer second = server(
                "/internal/runs",
                200,
                "{\"run_id\":\"run-1\",\"task_id\":\"task-1\",\"status\":\"PENDING\"}",
                secondCalls);
        first.start();
        second.start();
        try {
            AgentClient client = client(serverUrl(first), serverUrl(second));
            AgentDtos.StartRunRequest request = new AgentDtos.StartRunRequest(
                    "run-1", "task-1", 1L, "question", java.util.List.of(), java.util.Map.of());
            AgentDtos.StartRunResponse response = client.startRun(request);

            assertEquals("run-1", response.runId());
            assertEquals(1, firstCalls.get());
            assertEquals(1, secondCalls.get());
            assertTrue(client.getBaseUrls().size() == 2);
        } finally {
            first.stop(0);
            second.stop(0);
        }
    }

    @Test
    void baseUrlsOverrideSingleBaseUrlAndTrailingSlashesAreNormalized() {
        AppProperties properties = new AppProperties();
        properties.getAgent().setBaseUrl("http://127.0.0.1:8000");
        properties.getAgent().setBaseUrls("http://127.0.0.1:8001/, ,http://127.0.0.1:8002/");
        properties.getAgent().setInternalToken("token");
        AgentClient client = new AgentClient(properties, mapper());

        assertEquals(java.util.List.of("http://127.0.0.1:8001", "http://127.0.0.1:8002"), client.getBaseUrls());
    }

    private AgentClient client(String... urls) {
        AppProperties properties = new AppProperties();
        properties.getAgent().setBaseUrls(String.join(",", urls));
        properties.getAgent().setInternalToken("token");
        properties.getAgent().setBaseUrl("http://127.0.0.1:1");
        return new AgentClient(properties, mapper());
    }

    private ObjectMapper mapper() {
        return new ObjectMapper().setPropertyNamingStrategy(PropertyNamingStrategies.SNAKE_CASE);
    }

    private HttpServer server(String path, int status, String body, AtomicInteger calls) throws IOException {
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext(path, exchange -> {
            calls.incrementAndGet();
            exchange.getRequestBody().readAllBytes();
            byte[] payload = body.getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().add("Content-Type", "application/json");
            exchange.sendResponseHeaders(status, payload.length == 0 ? -1 : payload.length);
            if (payload.length > 0) {
                exchange.getResponseBody().write(payload);
            }
            exchange.close();
        });
        return server;
    }

    private String serverUrl(HttpServer server) {
        return "http://127.0.0.1:" + server.getAddress().getPort();
    }
}
