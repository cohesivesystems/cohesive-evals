// Sample only the Docker VM identified by the launcher. Times are Mach ticks.
#include <libproc.h>
#include <mach/mach_time.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/resource.h>
#include <unistd.h>

int main(int argc, char **argv) {
    if (argc != 2) return 1;
    int pid = atoi(argv[1]);
    mach_timebase_info_data_t scale;
    if (pid <= 0 || mach_timebase_info(&scale)) return 2;
    printf("%u %u\n", scale.numer, scale.denom);
    for (;;) {
        struct rusage_info_v4 usage;
        if (proc_pid_rusage(pid, RUSAGE_INFO_V4, (rusage_info_t *)&usage)) return 3;
        printf("%llu %llu %llu\n", mach_absolute_time(),
               usage.ri_user_time + usage.ri_system_time, usage.ri_runnable_time);
        fflush(stdout);
        usleep(1000);
    }
}
