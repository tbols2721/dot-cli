/* Linux benchmark helper only: no shell, credentials, data or network. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
extern char **environ;

static double millis(struct timespec t) {
    return (double)t.tv_sec * 1000.0 + (double)t.tv_nsec / 1000000.0;
}
static double cpu_millis(struct timeval t) {
    return (double)t.tv_sec * 1000.0 + (double)t.tv_usec / 1000.0;
}
int main(int argc, char **argv) {
    if (argc < 2 || argv[1][0] != '/') return 2;
    posix_spawn_file_actions_t actions;
    if (posix_spawn_file_actions_init(&actions)) return 2;
    int rc = posix_spawn_file_actions_addopen(&actions, STDIN_FILENO, "/dev/null", O_RDONLY, 0);
    if (!rc) rc = posix_spawn_file_actions_addopen(&actions, STDOUT_FILENO, "/dev/null", O_WRONLY, 0);
    if (!rc) rc = posix_spawn_file_actions_addopen(&actions, STDERR_FILENO, "/dev/null", O_WRONLY, 0);
    struct timespec begin, end;
    if (rc || clock_gettime(CLOCK_MONOTONIC, &begin)) {
        posix_spawn_file_actions_destroy(&actions);
        return 2;
    }
    pid_t pid;
    rc = posix_spawn(&pid, argv[1], &actions, NULL, &argv[1], environ);
    posix_spawn_file_actions_destroy(&actions);
    if (rc) return 2;
    int status;
    struct rusage usage;
    pid_t result;
    do { result = wait4(pid, &status, 0, &usage); } while (result == -1 && errno == EINTR);
    if (result != pid || clock_gettime(CLOCK_MONOTONIC, &end) ||
        !WIFEXITED(status) || WEXITSTATUS(status) != 0) return 2;
    printf("{\"wall_ms\":%.3f,\"cpu_ms\":%.3f,\"peak_rss_kib\":%ld}\n",
           millis(end) - millis(begin), cpu_millis(usage.ru_utime) + cpu_millis(usage.ru_stime),
           usage.ru_maxrss);
    return 0;
}
