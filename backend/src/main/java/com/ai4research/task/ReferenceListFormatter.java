package com.ai4research.task;

import java.util.ArrayList;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Repairs the Markdown boundary between reference entries.
 *
 * <p>The Agent writes reference entries with explicit blank lines, but older
 * tasks stored them with a single newline. GFM treats a single newline as a
 * soft break, so Pandoc renders all of those references as one paragraph. This
 * formatter only touches the reference section and is idempotent.</p>
 */
final class ReferenceListFormatter {

    private static final Pattern REFERENCE_HEADING = Pattern.compile(
            "(?im)^(#{1,6})[ \\t]*(?:\\d+(?:\\.\\d+)*[.、]?[ \\t]+)?"
                    + "(?:references?|bibliography|参考文献)[ \\t]*$");
    private static final Pattern NEXT_HEADING = Pattern.compile("(?m)^#{1,6}[ \\t]+.*$");
    private static final Pattern ENTRY_START = Pattern.compile("^\\s*\\[\\d+]\\s+.*$");

    private ReferenceListFormatter() {
    }

    static String normalize(String markdown) {
        if (markdown == null || markdown.isEmpty()) {
            return markdown;
        }
        Matcher heading = REFERENCE_HEADING.matcher(markdown);
        if (!heading.find()) {
            return markdown;
        }

        int sectionStart = heading.end();
        int sectionEnd = markdown.length();
        Matcher nextHeading = NEXT_HEADING.matcher(markdown);
        if (nextHeading.find(sectionStart)) {
            sectionEnd = nextHeading.start();
        }

        String section = markdown.substring(sectionStart, sectionEnd);
        List<String> entries = new ArrayList<>();
        List<String> preamble = new ArrayList<>();
        StringBuilder currentEntry = null;
        for (String rawLine : section.split("\\R", -1)) {
            String line = rawLine.strip();
            if (line.isEmpty()) {
                continue;
            }
            if (ENTRY_START.matcher(line).matches()) {
                if (currentEntry != null) {
                    entries.add(currentEntry.toString().strip());
                }
                currentEntry = new StringBuilder(line);
            } else if (currentEntry != null) {
                currentEntry.append(' ').append(line);
            } else {
                preamble.add(line);
            }
        }
        if (currentEntry != null) {
            entries.add(currentEntry.toString().strip());
        }
        if (entries.isEmpty()) {
            return markdown;
        }

        List<String> blocks = new ArrayList<>();
        if (!preamble.isEmpty()) {
            blocks.add(String.join("\n", preamble));
        }
        blocks.addAll(entries);

        StringBuilder output = new StringBuilder(markdown.substring(0, sectionStart));
        while (output.length() > 0 && Character.isWhitespace(output.charAt(output.length() - 1))) {
            output.setLength(output.length() - 1);
        }
        output.append("\n\n").append(String.join("\n\n", blocks));

        String trailing = markdown.substring(sectionEnd);
        if (trailing.isBlank()) {
            output.append("\n");
        } else {
            output.append("\n\n").append(trailing.strip());
        }
        return output.toString();
    }
}
