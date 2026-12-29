// SPDX-License-Identifier: Apache-2.0
#pragma once
#include <stddef.h>

int a55x_select_profile(const char *table, const char *release, const char *version,
                       char *profile, size_t capacity);
int a55x_activate_profile(const char *root, const char *profile);
