/* scripts/musl-memcpy.c against the plain way: every length, place and overlap that it treats apart. tools/musl_test.py builds it. */
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>

#define memcpy tested_memcpy
#include "../../scripts/musl-memcpy.c"
#undef memcpy

#define SIZE 65536

static void plain(unsigned char *d, const unsigned char *s, size_t n)
{
	if (d < s) for (size_t i = 0; i < n; i++) d[i] = s[i];
	else while (n--) d[n] = s[n];
}

/* memory with forbidden memory before and behind it */
static unsigned char *fenced(void)
{
	unsigned char *p = mmap(0, 3 * SIZE, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
	if (p == MAP_FAILED || mprotect(p + SIZE, SIZE, PROT_READ | PROT_WRITE)) abort();
	return p + SIZE;
}

static unsigned char *from, *to, *want, source[SIZE];
static long tests;

/* n bytes from `s` to `d`, in one piece of memory or from one to another; all of it has to be as the plain way leaves it */
static void one(unsigned char *a, size_t s, unsigned char *b, size_t d, size_t n, size_t look)
{
	size_t low = d > look ? d - look : 0, high = d + n + look < SIZE ? d + n + look : SIZE;
	plain(a + s, source + s, n);
	if (a != b) for (size_t i = low; i < high; i++) b[i] = 0xAA;
	else plain(a + low, source + low, high - low);
	plain(want + low, b + low, high - low);
	plain(want + d, a + s, n);
	void *r = a == b ? __memcpy_fwd(b + d, a + s, n) : tested_memcpy(b + d, a + s, n);
	tests++;
	for (size_t i = low; i < high; i++)
		if (r != b + d || b[i] != want[i]) {
			printf("%zu bytes from %zu to %zu%s: wrong at %zu\n", n, s, d, a == b ? " in the same memory" : "", i);
			exit(1);
		}
}

int main(void)
{
	from = fenced(); to = fenced(); want = fenced();
	unsigned x = 7;
	for (size_t i = 0; i < SIZE; i++) source[i] = (x = x * 1103515245 + 12345) >> 16;
	for (size_t n = 0; n <= 5000; n += n < 300 ? 1 : 41)
		for (size_t k = 0; k < 34; k++) {
			one(from, k, to, k * 7 % 33, n, 80);
			one(from, SIZE - n - k * 5 % 33, to, SIZE - n - k, n, 80);
		}
	/* over each other, to a lower address: that is what musl's memmove leaves to it */
	for (size_t n = 0; n <= 4600; n += n < 300 ? 1 : 61)
		for (size_t down = 0; down <= 150; down += n < 300 ? 1 : 7)
			for (size_t k = 0; k < 16; k += 5) one(from, 200 + k, from, 200 + k - down, n, 200);
	printf("memcpy: %ld copies are right\n", tests);
	return 0;
}
