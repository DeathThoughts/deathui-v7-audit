// SPDX-License-Identifier: Apache-2.0
#include "module_selector.h"

#include <errno.h>
#include <stdio.h>

int main(int argc, char **argv) {
    if (argc != 4) {
        fprintf(stderr, "Usage: %s TABLE UNAME_RELEASE UNAME_VERSION\n", argv[0]);
        return 1;
    }
    char selected[96];
    if (a55x_select_profile(argv[1], argv[2], argv[3], selected, sizeof(selected))) {
        printf("%d\n", errno);
        return 2;
    }
    puts(selected);
    return 0;
}
