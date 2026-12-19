package com.ai4research.bootstrap;

import com.ai4research.config.AppProperties;
import com.ai4research.project.Project;
import com.ai4research.project.ProjectRepository;
import com.ai4research.user.Role;
import com.ai4research.user.User;
import com.ai4research.user.UserRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

import java.util.UUID;

@Component
@Order(Ordered.HIGHEST_PRECEDENCE)
public class AdminBootstrap implements ApplicationRunner {

    private static final Logger log = LoggerFactory.getLogger(AdminBootstrap.class);

    private final AppProperties properties;
    private final UserRepository userRepository;
    private final ProjectRepository projectRepository;
    private final PasswordEncoder passwordEncoder;

    public AdminBootstrap(AppProperties properties,
                          UserRepository userRepository,
                          ProjectRepository projectRepository,
                          PasswordEncoder passwordEncoder) {
        this.properties = properties;
        this.userRepository = userRepository;
        this.projectRepository = projectRepository;
        this.passwordEncoder = passwordEncoder;
    }

    @Override
    @Transactional
    public void run(ApplicationArguments args) {
        String username = properties.getAdmin().getUsername();
        String password = properties.getAdmin().getPassword();
        if (username == null || username.isBlank() || password == null || password.isBlank()) {
            log.warn("Admin bootstrap skipped: APP_ADMIN_USERNAME/APP_ADMIN_PASSWORD are not configured");
            return;
        }

        User admin = userRepository.findByUsernameIgnoreCase(username.trim()).orElse(null);
        if (admin == null) {
            admin = new User();
            admin.setUsername(username.trim());
            admin.setPasswordHash(passwordEncoder.encode(password));
            admin.setDisplayName(
                    properties.getAdmin().getDisplayName() == null || properties.getAdmin().getDisplayName().isBlank()
                            ? "Administrator"
                            : properties.getAdmin().getDisplayName().trim());
            admin.setRole(Role.ADMIN);
            admin.setEnabled(true);
            admin.setTokenVersion(0);
            userRepository.saveAndFlush(admin);
            log.info("Bootstrapped admin account '{}'", admin.getUsername());
        }

        if (projectRepository.findFirstByOwnerIdOrderByCreatedAtAsc(admin.getId()).isEmpty()) {
            projectRepository.save(new Project(
                    UUID.randomUUID().toString(),
                    admin.getId(),
                    "默认研究项目",
                    "系统自动创建的默认研究项目"));
        }
    }
}
