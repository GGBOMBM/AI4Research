package com.ai4research.config;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.List;

@Component
@ConfigurationProperties(prefix = "app")
public class AppProperties {

    private Security security = new Security();
    private Quota quota = new Quota();
    private Cors cors = new Cors();
    private Admin admin = new Admin();
    private Registration registration = new Registration();
    private Mail mail = new Mail();
    private Agent agent = new Agent();
    private Minio minio = new Minio();
    private Export export = new Export();

    public Security getSecurity() {
        return security;
    }

    public void setSecurity(Security security) {
        this.security = security;
    }

    public Quota getQuota() {
        return quota;
    }

    public void setQuota(Quota quota) {
        this.quota = quota;
    }

    public Cors getCors() {
        return cors;
    }

    public void setCors(Cors cors) {
        this.cors = cors;
    }

    public Admin getAdmin() {
        return admin;
    }

    public void setAdmin(Admin admin) {
        this.admin = admin;
    }

    public Registration getRegistration() {
        return registration;
    }

    public void setRegistration(Registration registration) {
        this.registration = registration;
    }

    public Mail getMail() {
        return mail;
    }

    public void setMail(Mail mail) {
        this.mail = mail;
    }

    public Agent getAgent() {
        return agent;
    }

    public void setAgent(Agent agent) {
        this.agent = agent;
    }

    public Minio getMinio() {
        return minio;
    }

    public void setMinio(Minio minio) {
        this.minio = minio;
    }

    public Export getExport() {
        return export;
    }

    public void setExport(Export export) {
        this.export = export;
    }

    public static class Security {
        private String jwtSecret = "";
        private int jwtTtlHours = 24;

        public String getJwtSecret() {
            return jwtSecret;
        }

        public void setJwtSecret(String jwtSecret) {
            this.jwtSecret = jwtSecret;
        }

        public int getJwtTtlHours() {
            return jwtTtlHours;
        }

        public void setJwtTtlHours(int jwtTtlHours) {
            this.jwtTtlHours = jwtTtlHours;
        }
    }

    public static class Quota {
        private int dailyLimit = 3;
        private String zone = "Asia/Shanghai";

        public int getDailyLimit() {
            return dailyLimit;
        }

        public void setDailyLimit(int dailyLimit) {
            this.dailyLimit = dailyLimit;
        }

        public String getZone() {
            return zone;
        }

        public void setZone(String zone) {
            this.zone = zone;
        }
    }

    public static class Cors {
        private List<String> allowedOrigins = new ArrayList<>();

        public List<String> getAllowedOrigins() {
            return allowedOrigins;
        }

        public void setAllowedOrigins(List<String> allowedOrigins) {
            this.allowedOrigins = allowedOrigins;
        }
    }

    public static class Admin {
        private String username = "admin";
        private String password = "";
        private String displayName = "Administrator";

        public String getUsername() {
            return username;
        }

        public void setUsername(String username) {
            this.username = username;
        }

        public String getPassword() {
            return password;
        }

        public void setPassword(String password) {
            this.password = password;
        }

        public String getDisplayName() {
            return displayName;
        }

        public void setDisplayName(String displayName) {
            this.displayName = displayName;
        }
    }

    public static class Registration {
        private boolean enabled = true;
        private boolean emailVerificationRequired = false;

        public boolean isEnabled() {
            return enabled;
        }

        public void setEnabled(boolean enabled) {
            this.enabled = enabled;
        }

        public boolean isEmailVerificationRequired() {
            return emailVerificationRequired;
        }

        public void setEmailVerificationRequired(boolean emailVerificationRequired) {
            this.emailVerificationRequired = emailVerificationRequired;
        }
    }

    public static class Mail {
        private boolean enabled = false;
        private String from = "no-reply@ai4research.local";
        private String webBaseUrl = "http://127.0.0.1:5173";
        private int verificationTtlHours = 24;
        private int resetTtlMinutes = 30;

        public boolean isEnabled() {
            return enabled;
        }

        public void setEnabled(boolean enabled) {
            this.enabled = enabled;
        }

        public String getFrom() {
            return from;
        }

        public void setFrom(String from) {
            this.from = from;
        }

        public String getWebBaseUrl() {
            return webBaseUrl;
        }

        public void setWebBaseUrl(String webBaseUrl) {
            this.webBaseUrl = webBaseUrl;
        }

        public int getVerificationTtlHours() {
            return verificationTtlHours;
        }

        public void setVerificationTtlHours(int verificationTtlHours) {
            this.verificationTtlHours = verificationTtlHours;
        }

        public int getResetTtlMinutes() {
            return resetTtlMinutes;
        }

        public void setResetTtlMinutes(int resetTtlMinutes) {
            this.resetTtlMinutes = resetTtlMinutes;
        }
    }

    public static class Agent {
        private String baseUrl = "http://localhost:8000";
        private String baseUrls = "";
        private String internalToken = "";
        private int startTimeoutSeconds = 30;
        private int streamMaxReconnects = 8;
        private long tokenBudget = 200000;

        public String getBaseUrl() {
            return baseUrl;
        }

        public void setBaseUrl(String baseUrl) {
            this.baseUrl = baseUrl;
        }

        public String getBaseUrls() {
            return baseUrls;
        }

        public void setBaseUrls(String baseUrls) {
            this.baseUrls = baseUrls;
        }

        public String getInternalToken() {
            return internalToken;
        }

        public void setInternalToken(String internalToken) {
            this.internalToken = internalToken;
        }

        public int getStartTimeoutSeconds() {
            return startTimeoutSeconds;
        }

        public void setStartTimeoutSeconds(int startTimeoutSeconds) {
            this.startTimeoutSeconds = startTimeoutSeconds;
        }

        public int getStreamMaxReconnects() {
            return streamMaxReconnects;
        }

        public void setStreamMaxReconnects(int streamMaxReconnects) {
            this.streamMaxReconnects = streamMaxReconnects;
        }

        public long getTokenBudget() {
            return tokenBudget;
        }

        public void setTokenBudget(long tokenBudget) {
            this.tokenBudget = tokenBudget;
        }
    }

    public static class Minio {
        private String endpoint = "http://localhost:9000";
        private String accessKey = "";
        private String secretKey = "";
        private String bucketExports = "ai4research-exports";

        public String getEndpoint() {
            return endpoint;
        }

        public void setEndpoint(String endpoint) {
            this.endpoint = endpoint;
        }

        public String getAccessKey() {
            return accessKey;
        }

        public void setAccessKey(String accessKey) {
            this.accessKey = accessKey;
        }

        public String getSecretKey() {
            return secretKey;
        }

        public void setSecretKey(String secretKey) {
            this.secretKey = secretKey;
        }

        public String getBucketExports() {
            return bucketExports;
        }

        public void setBucketExports(String bucketExports) {
            this.bucketExports = bucketExports;
        }
    }

    public static class Export {
        private String pandocPath = "pandoc";
        private String pdfEngine = "xelatex";
        private String cjkFont = "Microsoft YaHei";
        private int timeoutSeconds = 120;
        private String docxReferenceDoc = "";
        private String pdfHeaderInclude = "";
        private String pdfTemplate = "";
        private String cacheVersion = "1";

        public String getPandocPath() {
            return pandocPath;
        }

        public void setPandocPath(String pandocPath) {
            this.pandocPath = pandocPath;
        }

        public String getPdfEngine() {
            return pdfEngine;
        }

        public void setPdfEngine(String pdfEngine) {
            this.pdfEngine = pdfEngine;
        }

        public String getCjkFont() {
            return cjkFont;
        }

        public void setCjkFont(String cjkFont) {
            this.cjkFont = cjkFont;
        }

        public int getTimeoutSeconds() {
            return timeoutSeconds;
        }

        public void setTimeoutSeconds(int timeoutSeconds) {
            this.timeoutSeconds = timeoutSeconds;
        }

        public String getDocxReferenceDoc() {
            return docxReferenceDoc;
        }

        public void setDocxReferenceDoc(String docxReferenceDoc) {
            this.docxReferenceDoc = docxReferenceDoc;
        }

        public String getPdfHeaderInclude() {
            return pdfHeaderInclude;
        }

        public void setPdfHeaderInclude(String pdfHeaderInclude) {
            this.pdfHeaderInclude = pdfHeaderInclude;
        }

        public String getPdfTemplate() {
            return pdfTemplate;
        }

        public void setPdfTemplate(String pdfTemplate) {
            this.pdfTemplate = pdfTemplate;
        }

        public String getCacheVersion() {
            return cacheVersion;
        }

        public void setCacheVersion(String cacheVersion) {
            this.cacheVersion = cacheVersion;
        }
    }
}
