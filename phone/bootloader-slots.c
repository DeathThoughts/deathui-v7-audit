// Runs the slot code of the A55's own main bootloader (sboot.bin) as a normal program. bootloader_slots.py starts it.
//
// Real: every decision about slots, tries and marks, because Samsung's code makes it here too.
// Pretended: the storage, the attribute that names the boot area, the restart, and Android.
// Not here: the second stage of the bootloader is encrypted. Only what the first stage does before it is copied, it
// loads the marks of the boot area in use.
#include <fcntl.h>
#include <setjmp.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

#define BASE 0xf47fc000UL   // where the code of the file expects to lie
#define SIZE 0xa00000
#define MARKS 0x14f4b000UL  // where it expects the marks
#define PMU 0x11860000UL    // registers that keep their values over a restart
#define PAGE 4096
#define MARK 1              // this bootloader has started before
#define RETURNED 2          // the other slot was left for this one, or this one has to be kept for a way back

static uint8_t slot_record[2 * PAGE], marks[2][2 * PAGE];
static uint32_t area = 1;
static jmp_buf restart;
static struct { uint8_t a[20]; uint32_t block, b, id; uint8_t c[64]; } slotinfo = {.id = 1}, exdm = {.id = 2};

static int slot(void) { return area == 2; }

static int say(const char *format, ...) {
    char text[400];
    va_list values;
    va_start(values, format);
    vsnprintf(text, sizeof text, format, values);
    va_end(values);
    text[strcspn(text, "\r\n")] = 0;
    const char *shown[] = {"[EXAB]", "Active Slot", "skip", "Invalid", "not valid", "fail"};
    if (strstr(text, "Status") || strstr(text, "Snapshot") || strstr(text, "Current Slot")) return 0;
    for (unsigned i = 0; i < sizeof shown / sizeof *shown; i++)
        if (strstr(text, shown[i])) return printf("    | %s\n", text);
    return 0;
}

static void *partition(const char *name, int of_this_slot) {
    (void)of_this_slot;
    if (!strcmp(name, "SLOTINFO")) return &slotinfo;
    if (!strcmp(name, "EXDM")) return &exdm;
    printf("asked for the partition %s\n", name);
    exit(1);
}

static uint8_t *place(uint32_t id, uint32_t block) { return (id == 1 ? slot_record : marks[slot()]) + block * 512; }
static void load(void *to, uint32_t id, uint32_t block, uint32_t size) { memcpy(to, place(id, block), size); }
static void store(void *from, uint32_t id, uint32_t block, uint32_t size) { memcpy(place(id, block), from, size); }
static int get_area(uint32_t *to) { *to = area; return 0; }
static int set_area(uint32_t to) { area = to; return 0; }
static void nothing(void) {}

static void reboot(int reason, const char *text, const char *name, const char *more) {
    (void)reason, (void)more;
    printf("    > the bootloader restarts the phone: \"%s\", slot %s\n", text, name);
    longjmp(restart, 1);
}

// Puts a jump to one of the functions above in the place of a function of the bootloader.
static void replace(unsigned long at, void *with) {
    uint32_t *code = (uint32_t *)(BASE + at);
    code[0] = 0x58000050;  // ldr x16, #8
    code[1] = 0xd61f0200;  // br x16
    memcpy(code + 2, &with, 8);
}

static uint32_t mark_of(int number) {
    uint32_t value;
    memcpy(&value, marks[number] + PAGE + 4, 4);
    return value;
}

static void show(void) {
    for (int i = 0; i < 2; i++) {
        uint8_t *s = slot_record + 2048 + 4 + 8 * i;
        printf("%s slot %c: %s%s%s, %d tries%s%s", i ? "  |" : "   ", 'A' + i, s[0] ? "can start" : "cannot start",
               s[1] ? ", chosen" : "", s[2] ? ", good" : "", s[3], mark_of(i) & MARK ? ", bootloader good" : "",
               mark_of(i) & RETURNED ? ", way back" : "");
    }
    printf("  |  boot area %u\n", area);
}

static int start(const unsigned long *steps) {
    if (setjmp(restart)) return -1;
    int from = slot();
    memcpy((void *)MARKS, marks[from], 2 * PAGE);
    for (int i = 0; i < 3; i++) ((void (*)(void))(BASE + steps[i]))();
    return from;
}

static void read_file(const char *name, void *to, size_t size, size_t at_least) {
    int file = open(name, O_RDONLY);
    if (file < 0 || (size_t)read(file, to, size) < at_least) { perror(name); exit(1); }
    close(file);
}

// sboot.bin record marks_a marks_b area works|fails dead|alive partition() clear_debug_data()
int main(int argc, char **argv) {
    if (argc != 10) return 2;
    setvbuf(stdout, 0, _IOLBF, 0);
    int fixed = MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED, all = PROT_READ | PROT_WRITE | PROT_EXEC;
    if (mmap((void *)BASE, SIZE, all, fixed, -1, 0) == MAP_FAILED ||
        mmap((void *)PMU, 4 * PAGE, all, fixed, -1, 0) == MAP_FAILED ||
        mmap((void *)MARKS, 2 * PAGE, all, fixed, -1, 0) == MAP_FAILED) { perror("mmap"); return 1; }
    read_file(argv[1], (void *)BASE, SIZE, 5 << 20);
    read_file(argv[2], slot_record + 2048, 32, 32);
    read_file(argv[3], marks[0], 2 * PAGE, 2 * PAGE);
    read_file(argv[4], marks[1], 2 * PAGE, 2 * PAGE);
    area = atoi(argv[5]);
    int android_works = !strcmp(argv[6], "works"), dead = !strcmp(argv[7], "dead");
    const unsigned long steps[] = {0x4fba0, 0x4fc74, 0x4fde4};  // it has started; a signal of Android; tries of Android
    replace(0x63f88, say);
    replace(0x443d0, get_area);
    replace(0x44330, set_area);
    replace(0x502f4, load);
    replace(0x504f0, store);
    replace(0x8686c, reboot);
    replace(strtoul(argv[8], 0, 16), partition);
    replace(strtoul(argv[9], 0, 16), nothing);
    __builtin___clear_cache((char *)BASE, (char *)BASE + SIZE);

    show();
    int first = slot(), good = 0;
    for (int number = 1; number <= 20 && good < 2; number++) {
        printf("start %d, boot area %u\n", number, area);
        if (dead && slot() != first) {
            puts("    (pretended: the main bootloader does not come up, and the second stage goes back)");
            area = 3 - area;
            continue;
        }
        int from = start(steps);
        *(uint8_t *)(BASE + 0x925328) = 0;  // what it keeps in memory is gone after a restart
        show();
        if (from < 0) continue;
        if (from != first && !android_works) { puts("    Android does not come up, the phone restarts"); continue; }
        slot_record[2048 + 4 + 8 * from + 2] = 1;
        printf("    Android of slot %c starts\n", 'A' + from);
        good = from == first ? 2 : good + 1;
    }
    return 0;
}
