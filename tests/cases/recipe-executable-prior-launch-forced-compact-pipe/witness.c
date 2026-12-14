/* SPDX-License-Identifier: GPL-3.0-or-later */
#include <fcntl.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

int main(int argc, char **argv) {
    if (argc != 1)
        return 90;
    const char *flags = getenv("MAKEFLAGS");
    if (!flags || !strstr(flags, "--jobserver-auth="))
        return 91;
    const int initial = strcmp(argv[0], "./prior") == 0;
    const char *marker = initial ? "prior.marker" : "completed";
    int fd = open(marker, O_CREAT | O_WRONLY | O_TRUNC, 0644);
    if (fd < 0 || write(fd, "ran\n", 4) != 4 || close(fd) != 0)
        return 92;
    if (initial && (write(STDERR_FILENO, "prior err\n", 10) != 10 || unlink(argv[0]) != 0))
        return 93;
    return 0;
}
