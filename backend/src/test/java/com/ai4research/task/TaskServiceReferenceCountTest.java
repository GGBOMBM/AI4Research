package com.ai4research.task;

import com.ai4research.common.ApiException;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;

import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class TaskServiceReferenceCountTest {

    @Test
    void normalizesReferenceCountFromStringAndKeepsOtherOptions() {
        Map<String, Object> result = TaskService.normalizeOptions(
                Map.of("reference_count", "10", "another_option", true));

        assertEquals(10, result.get("reference_count"));
        assertEquals(true, result.get("another_option"));
        assertEquals(200, TaskService.normalizeOptions(Map.of("reference_count", 200)).get("reference_count"));
    }

    @Test
    void keepsDefaultWhenReferenceCountIsAbsent() {
        Map<String, Object> result = TaskService.normalizeOptions(Map.of("another_option", 1));

        assertFalse(result.containsKey("reference_count"));
        assertEquals(1, result.get("another_option"));
        assertTrue(TaskService.normalizeOptions(null).isEmpty());
    }

    @Test
    void rejectsOutOfRangeAndNonIntegerReferenceCounts() {
        for (Object invalid : new Object[]{1, 201, 4.5, "abc", true}) {
            ApiException exception = assertThrows(
                    ApiException.class,
                    () -> TaskService.normalizeOptions(Map.of("reference_count", invalid)));
            assertEquals(HttpStatus.BAD_REQUEST, exception.getStatus());
            assertEquals("INVALID_REFERENCE_COUNT", exception.getCode());
        }
    }
}
