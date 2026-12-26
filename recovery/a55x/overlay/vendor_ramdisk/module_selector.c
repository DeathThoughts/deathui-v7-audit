// SPDX-License-Identifier: Apache-2.0
#include "module_selector.h"

#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define PROFILE_CAPACITY 96

enum profile_priority {
    FALLBACK,
    BASE_RELEASE,
    EXACT_RELEASE,
    EXACT_RELEASE_AND_VERSION,
    PROFILE_PRIORITIES,
};

static int valid_profile(const char *name) {
    if (!name[0] || name[0] == '.' || strlen(name) >= PROFILE_CAPACITY || strstr(name, "..")) return 0;
    for (; *name; ++name) {
        if (!((*name >= 'a' && *name <= 'z') || (*name >= 'A' && *name <= 'Z') ||
              (*name >= '0' && *name <= '9') || *name == '.' || *name == '_' || *name == '-')) {
            return 0;
        }
    }
    return 1;
}

int a55x_select_profile(const char *table, const char *release, const char *version,
                       char *profile, size_t capacity) {
    if (!capacity) { errno = EINVAL; return -1; }
    profile[0] = '\0';
    FILE *file = fopen(table, "re");
    if (!file) return -1;
    int error = 0;
    char matched[PROFILE_PRIORITIES][PROFILE_CAPACITY] = {0};
    int highest = -1;
    const size_t base_length = strcspn(release, "-+");
    char line[512];
    while (fgets(line, sizeof(line), file)) {
        if (!strchr(line, '\n') && !feof(file)) { error = EOVERFLOW; break; }
        line[strcspn(line, "\r\n")] = '\0';
        if (!line[0] || line[0] == '#') continue;
        char *build = strchr(line, '\t');
        char *bank = build ? strchr(build + 1, '\t') : NULL;
        if (!build || !bank || strchr(bank + 1, '\t')) { error = EINVAL; break; }
        *build++ = '\0';
        *bank++ = '\0';
        if (!line[0] || !build[0] || !valid_profile(bank)) { error = EINVAL; break; }
        enum profile_priority priority;
        if (!strcmp(line, "*")) {
            if (strcmp(build, "*")) { error = EINVAL; break; }
            priority = FALLBACK;
        } else if (strcmp(build, "*")) {
            if (strcmp(line, release) || strcmp(build, version)) continue;
            priority = EXACT_RELEASE_AND_VERSION;
        } else if (strpbrk(line, "-+")) {
            if (strcmp(line, release)) continue;
            priority = EXACT_RELEASE;
        } else {
            // A base version ignores the kernel's -/+ localversion and build date.
            if (strlen(line) != base_length || strncmp(line, release, base_length)) continue;
            priority = BASE_RELEASE;
        }
        if (matched[priority][0]) { error = EEXIST; break; }
        strcpy(matched[priority], bank);
        if ((int)priority > highest) highest = priority;
    }
    if (ferror(file) && !error) error = EIO;
    fclose(file);
    if (!error && highest < 0) error = ENOENT;
    if (!error && strlen(matched[highest]) >= capacity) error = ENAMETOOLONG;
    if (error) {
        errno = error;
        return -1;
    }
    strcpy(profile, matched[highest]);
    return 0;
}

static int path(char *output, size_t capacity, const char *root, const char *relative) {
    int length = snprintf(output, capacity, "%s%s%s", root, !strcmp(root, "/") ? "" : "/", relative);
    if (length < 0 || (size_t)length >= capacity) { errno = ENAMETOOLONG; return -1; }
    return 0;
}

static int ensure_directory(const char *name) {
    struct stat st;
    if (mkdir(name, 0755) == 0) return 0;
    if (errno != EEXIST || lstat(name, &st)) return -1;
    if (!S_ISDIR(st.st_mode)) { errno = ENOTDIR; return -1; }
    return 0;
}

int a55x_activate_profile(const char *root, const char *profile) {
    if (root[0] != '/' || !valid_profile(profile)) { errno = EINVAL; return -1; }
    const char *required[] = {
        "lib/modules/modules.load", "lib/modules/modules.dep", "lib/modules/sgpu.ko",
        "lib/firmware/sgpu/vangogh_lite_unified_evt0_e.bin",
        "lib/firmware/sgpu/vangogh_lite_unified_evt0_b.bin",
    };
    char relative[256], full[PATH_MAX];
    struct stat st;
    for (size_t i = 0; i < sizeof(required) / sizeof(required[0]); ++i) {
        snprintf(relative, sizeof(relative), "a55x-module-sets/%s/%s", profile, required[i]);
        if (path(full, sizeof(full), root, relative) || stat(full, &st)) return -1;
        if (!S_ISREG(st.st_mode) || !st.st_size) { errno = EINVAL; return -1; }
    }
    snprintf(relative, sizeof(relative), "a55x-module-sets/%s/vendor/firmware/tsp", profile);
    if (path(full, sizeof(full), root, relative) || stat(full, &st)) return -1;
    if (!S_ISDIR(st.st_mode)) { errno = ENOTDIR; return -1; }

    const char *parents[] = {"lib", "vendor", "vendor/firmware"};
    for (size_t i = 0; i < sizeof(parents) / sizeof(parents[0]); ++i) {
        if (path(full, sizeof(full), root, parents[i]) || ensure_directory(full)) return -1;
    }
    const char *destinations[] = {"lib/modules", "lib/firmware", "vendor/firmware/tsp"};
    const char *prefixes[] = {"../", "../", "../../"};
    char links[3][PATH_MAX], targets[3][256];
    int needed[3] = {0}, created[3] = {0};
    for (size_t i = 0; i < 3; ++i) {
        if (path(links[i], sizeof(links[i]), root, destinations[i])) return -1;
        snprintf(targets[i], sizeof(targets[i]), "%sa55x-module-sets/%s/%s", prefixes[i], profile, destinations[i]);
        if (lstat(links[i], &st)) {
            if (errno != ENOENT) return -1;
            needed[i] = 1;
        } else {
            char existing[256];
            ssize_t size = readlink(links[i], existing, sizeof(existing) - 1);
            if (!S_ISLNK(st.st_mode) || size < 0) { errno = EEXIST; return -1; }
            existing[size] = '\0';
            if (strcmp(existing, targets[i])) { errno = EEXIST; return -1; }
        }
    }
    for (size_t i = 0; i < 3; ++i) {
        if (!needed[i]) continue;
        if (symlink(targets[i], links[i])) {
            int error = errno;
            for (size_t j = 0; j < i; ++j) if (created[j]) unlink(links[j]);
            errno = error;
            return -1;
        }
        created[i] = 1;
    }
    return 0;
}
