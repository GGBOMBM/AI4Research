package com.ai4research.task;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

class ReferenceListFormatterTest {

    @Test
    void separatesReferenceEntriesThatWereJoinedBySingleNewlines() {
        String input = """
                # Literature Review

                Body text [1, 2].

                ## References
                [1] First Author. First paper. Venue, 2024. https://doi.org/10.1/first
                [2] Second Author. Second paper. Venue, 2025. https://doi.org/10.1/second
                [3] Third Author. Third paper. Venue, 2026. https://doi.org/10.1/third
                """;

        String output = ReferenceListFormatter.normalize(input);

        assertTrue(output.contains("[1] First Author. First paper. Venue, 2024. https://doi.org/10.1/first"
                + "\n\n[2] Second Author. Second paper. Venue, 2025. https://doi.org/10.1/second"
                + "\n\n[3] Third Author. Third paper. Venue, 2026. https://doi.org/10.1/third"));
        assertFalse(output.contains("https://doi.org/10.1/first [2]"));
        assertFalse(output.contains("[2] Second Author. Second paper. Venue, 2025. https://doi.org/10.1/second [3]"));
    }

    @Test
    void supportsChineseHeadingAndNumberedHeading() {
        String chinese = """
                ## 参考文献
                [1] 第一作者. 第一篇论文. 期刊, 2024.
                [2] 第二作者. 第二篇论文. 期刊, 2025.
                """;
        String numberedEnglish = """
                ## 8. References
                [1] First paper.
                [2] Second paper.
                """;

        assertTrue(ReferenceListFormatter.normalize(chinese).contains("[1] 第一作者. 第一篇论文. 期刊, 2024.\n\n[2]"));
        assertTrue(ReferenceListFormatter.normalize(numberedEnglish).contains("[1] First paper.\n\n[2] Second paper."));
    }

    @Test
    void isIdempotentAndKeepsContentAfterTheReferenceSection() {
        String input = """
                # Review

                ## References
                [1] First.
                [2] Second.

                ## Appendix
                Appendix text stays here.
                """;

        String once = ReferenceListFormatter.normalize(input);
        String twice = ReferenceListFormatter.normalize(once);

        assertEquals(once, twice);
        assertTrue(once.contains("[1] First.\n\n[2] Second.\n\n## Appendix\nAppendix text stays here."));
    }

    @Test
    void leavesUnrelatedMarkdownUntouched() {
        String input = "# Review\n\nNo reference section here.\n";

        assertEquals(input, ReferenceListFormatter.normalize(input));
        assertNull(ReferenceListFormatter.normalize(null));
        assertEquals("", ReferenceListFormatter.normalize(""));
    }

    @Test
    void doesNotRewriteAReferenceSectionWithoutBracketEntries() {
        String input = "## References\n\n1. First.\n2. Second.\n";

        assertEquals(input, ReferenceListFormatter.normalize(input));
    }
}
