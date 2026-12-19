package com.ai4research.auth;

import com.ai4research.common.ApiException;
import com.ai4research.config.AppProperties;
import com.ai4research.user.User;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.mail.SimpleMailMessage;
import org.springframework.mail.javamail.JavaMailSender;
import org.springframework.stereotype.Service;

@Service
public class EmailService {

    private final ObjectProvider<JavaMailSender> senderProvider;
    private final AppProperties properties;
    private final String mailHost;

    public EmailService(ObjectProvider<JavaMailSender> senderProvider,
                        AppProperties properties,
                        @Value("${spring.mail.host:}") String mailHost) {
        this.senderProvider = senderProvider;
        this.properties = properties;
        this.mailHost = mailHost;
    }

    public boolean isAvailable() {
        return properties.getMail().isEnabled()
                && mailHost != null
                && !mailHost.isBlank()
                && senderProvider.getIfAvailable() != null;
    }

    public void sendVerification(User user, String token) {
        String link = baseUrl() + "/verify-email?token=" + token;
        String name = user.getDisplayName() == null || user.getDisplayName().isBlank()
                ? user.getUsername()
                : user.getDisplayName();
        send(
                user.getEmail(),
                "验证你的 AI4Research 邮箱",
                "你好，" + name + "：\n\n"
                        + "请点击以下链接验证你的邮箱：\n" + link + "\n\n"
                        + "链接将在 " + properties.getMail().getVerificationTtlHours() + " 小时后失效。\n"
                        + "如果这不是你本人操作，请忽略此邮件。\n");
    }

    public void sendPasswordReset(User user, String token) {
        String link = baseUrl() + "/reset-password?token=" + token;
        String name = user.getDisplayName() == null || user.getDisplayName().isBlank()
                ? user.getUsername()
                : user.getDisplayName();
        send(
                user.getEmail(),
                "重置你的 AI4Research 密码",
                "你好，" + name + "：\n\n"
                        + "请点击以下链接重置密码：\n" + link + "\n\n"
                        + "链接将在 " + properties.getMail().getResetTtlMinutes() + " 分钟后失效。\n"
                        + "如果这不是你本人操作，请忽略此邮件。\n");
    }

    private void send(String to, String subject, String text) {
        if (to == null || to.isBlank()) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "EMAIL_MISSING", "账号未绑定邮箱");
        }
        if (!isAvailable()) {
            throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "MAIL_UNAVAILABLE", "邮件服务暂不可用，请联系管理员");
        }
        SimpleMailMessage message = new SimpleMailMessage();
        message.setFrom(properties.getMail().getFrom());
        message.setTo(to);
        message.setSubject(subject);
        message.setText(text);
        try {
            senderProvider.getObject().send(message);
        } catch (Exception ex) {
            throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "MAIL_UNAVAILABLE", "邮件发送失败，请稍后重试");
        }
    }

    private String baseUrl() {
        String value = properties.getMail().getWebBaseUrl();
        if (value == null || value.isBlank()) {
            return "http://127.0.0.1:5173";
        }
        return value.endsWith("/") ? value.substring(0, value.length() - 1) : value;
    }
}
