/* scripts/musl-cache.c over a small stand-in for musl's allocator, which counts what it has given out. tools/musl_test.py builds it. */
#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <sys/wait.h>
#include <unistd.h>
#include <malloc.h>

size_t stand_in_size(void *);
#define malloc_usable_size stand_in_size
#include "../../scripts/musl-cache.c"

#define MB ((size_t)1 << 20)
#define CHECK(what, ...) do { if (!(what)) { printf("cache: " __VA_ARGS__); puts(""); exit(1); } } while (0)

/* each block has its size before it */
static size_t out, calls;
size_t stand_in_size(void *p) { return ((size_t *)p)[-2]; }
void *__libc_malloc_impl(size_t n)
{
	size_t *p = malloc(n + 16);
	if (!p) abort();
	*p = n;
	__atomic_fetch_add(&out, n, __ATOMIC_RELAXED);
	__atomic_fetch_add(&calls, 1, __ATOMIC_RELAXED);
	for (size_t i = 0; i < n / 8; i += 7) p[2 + i] = ~(size_t)0;
	return p + 2;
}
void __libc_free(void *p) { __atomic_fetch_sub(&out, stand_in_size(p), __ATOMIC_RELAXED); free((size_t *)p - 2); }
void *__libc_realloc(void *p, size_t n)
{
	size_t old = stand_in_size(p);
	size_t *q = realloc((size_t *)p - 2, n + 16);
	if (!q) abort();
	*q = n;
	__atomic_fetch_add(&out, n - old, __ATOMIC_RELAXED);
	return q + 2;
}
int __malloc_allzerop(void *p) { return 0; }

/* Asks for blocks of `size`, `total` bytes together, and frees them. */
static void burst(size_t size, size_t total)
{
	size_t n = total / size;
	void **p = malloc(n * sizeof *p);
	for (size_t i = 0; i < n; i++) p[i] = __cache_malloc(size);
	for (size_t i = 0; i < n; i++) __cache_free(p[i]);
	free(p);
}

/* What a thread keeps, with `live` bytes in use: that must not change it. */
static void limits(size_t live)
{
	size_t n = live / 1024, limit = MOST, fits = (ROUND < MOST ? ROUND : MOST) * 8 / 10;
	void **p = malloc((n + 1) * sizeof *p);
	for (size_t i = 0; i < n; i++) p[i] = __cache_malloc(1024);
	CHECK(out == live, "%zu bytes in use, but %zu asked for", live, out);
	for (size_t size = 24; size <= MB; size = size * 3 / 2) {
		burst(size, 8 * limit);
		CHECK(out - live <= limit, "%zu bytes kept with %zu in use, after blocks of %zu", out - live, live, size);
	}
	/* what fits is not asked for again */
	burst(100000, fits);
	burst(100000, fits);
	size_t before = calls;
	for (int i = 0; i < 20; i++) burst(100000, fits);
	CHECK(calls == before, "%zu blocks asked for again with %zu bytes in use", calls - before, live);
	/* what nobody asks for any more goes, though there is room for it */
	__cache_flush();
	burst(100000, limit * 4 / 10);
	for (int i = 0; i < 10; i++) burst(3000, limit * 3 / 10);
	CHECK(out - live <= limit * 35 / 100, "%zu bytes kept, more than half of them for nothing", out - live);
	for (size_t i = 0; i < n; i++) __cache_free(p[i]);
	__cache_flush();
	CHECK(out == 0, "%zu bytes are left at the end of a thread", out);
	free(p);
}

/* Blocks of all sizes, some megabytes of each: whatever a thread did before, it keeps no more than the limit of them. */
static void page_of_all_sizes(const char *after)
{
	for (size_t size = 600; size < MB; size = size * 13 / 10) burst(size, 6 * MB);
	CHECK(out <= MOST, "%zu bytes kept %s, with nothing in use", out, after);
}

static void *handed[64];
static size_t given, taken;
static pthread_cond_t moved = PTHREAD_COND_INITIALIZER;
static pthread_mutex_t belt = PTHREAD_MUTEX_INITIALIZER;
#define HANDED 5000

/* asks for blocks that another thread frees */
static void *maker(void *a)
{
	for (int i = 0; i < HANDED; i++) {
		void *p = __cache_malloc(60000);
		pthread_mutex_lock(&belt);
		while (given - taken == 64) pthread_cond_wait(&moved, &belt);
		handed[given++ % 64] = p;
		pthread_cond_broadcast(&moved);
		pthread_mutex_unlock(&belt);
	}
	pthread_mutex_lock(&belt);
	while (given != taken) pthread_cond_wait(&moved, &belt);
	pthread_mutex_unlock(&belt);
	page_of_all_sizes("by a thread whose blocks another one freed");
	__cache_flush();
	return 0;
}

/* What leaves a thread by other ways than free: lists that grow past the largest block that is kept, and blocks for another thread.
 * A limit that followed a count of what is in use grew without end here. */
static void other_ways(void)
{
	page_of_all_sizes("at first");
	for (int i = 0; i < 2000; i++) {
		size_t n = 4096;
		void *p = __cache_malloc(n);
		while (n < 4 * MB) p = __cache_realloc(p, n *= 2);
		__cache_free(p);
	}
	page_of_all_sizes("after lists that grew past 1 MB");
	__cache_flush();
	CHECK(out == 0, "%zu bytes are left after lists that grew", out);
	pthread_t t;
	pthread_create(&t, 0, maker, 0);
	for (int i = 0; i < HANDED; i++) {
		pthread_mutex_lock(&belt);
		while (given == taken) pthread_cond_wait(&moved, &belt);
		void *p = handed[taken % 64];
		pthread_mutex_unlock(&belt);
		__cache_free(p);
		if (i == HANDED - 1) __cache_flush();
		pthread_mutex_lock(&belt);
		taken++;
		pthread_cond_broadcast(&moved);
		pthread_mutex_unlock(&belt);
	}
	pthread_join(t, 0);
	page_of_all_sizes("by the thread that freed the blocks of another");
	__cache_flush();
	CHECK(out == 0, "%zu bytes are left after the blocks of another thread", out);
}

/* Threads that take, grow and free blocks, also those of each other, and look whether what they wrote is still there. */
struct item { unsigned char *p; size_t n; unsigned char mark; };
static struct item shared[256];
static pthread_mutex_t door = PTHREAD_MUTEX_INITIALIZER;

static unsigned next(unsigned *s) { *s ^= *s << 13; *s ^= *s >> 17; *s ^= *s << 5; return *s; }

static size_t some_size(unsigned *s)
{
	unsigned kind = next(s) % 100;
	if (kind < 65) return next(s) % 300;
	if (kind < 90) return next(s) % 20000;
	if (kind < 98) return ((size_t)1 << (4 + next(s) % 17)) + next(s) % 3 - 1;
	return next(s) % (2 * MB);
}

static void mark(struct item *i) { for (size_t k = 0; k < i->n; k += i->n > 512 && k > 64 ? 509 : 1) i->p[k] = i->mark; if (i->n) i->p[i->n - 1] = i->mark; }
static void look(struct item *i, size_t n)
{
	for (size_t k = 0; k < n; k += i->n > 512 && k > 64 ? 509 : 1) CHECK(i->p[k] == i->mark, "a block of %zu bytes was written to by another at %zu", i->n, k);
	CHECK(n < i->n || !n || i->p[n - 1] == i->mark, "the end of a block of %zu bytes was written to by another", n);
}

static void *work(void *a)
{
	unsigned s = 2463534242u + 7919 * (unsigned)(uintptr_t)a;
	static _Thread_local struct item own[512];
	for (long r = 0; r < 150000; r++) {
		struct item *i = &own[next(&s) % 512];
		unsigned what = next(&s) % 4;
		if (i->p && what == 0) {
			size_t old = i->n;
			i->n = some_size(&s);
			i->p = __cache_realloc(i->p, i->n);
			struct item start = { i->p, old, i->mark };
			look(&start, old < i->n ? old : i->n);
		} else if (i->p && what == 1) {
			pthread_mutex_lock(&door);
			struct item *o = &shared[next(&s) % 256], t = *o;
			*o = *i; *i = t;
			pthread_mutex_unlock(&door);
		} else if (i->p) {
			look(i, i->n);
			__cache_free(i->p);
			i->p = 0;
			continue;
		} else {
			i->n = some_size(&s);
			i->p = what ? __cache_malloc(i->n) : __cache_calloc(i->n);
			for (size_t k = 0; !what && k < i->n; k++) CHECK(!i->p[k], "a block of %zu bytes is not empty at %zu", i->n, k);
		}
		if (i->p) { i->mark = next(&s); mark(i); }
	}
	for (int k = 0; k < 512; k++) if (own[k].p) { look(&own[k], own[k].n); __cache_free(own[k].p); }
	__cache_flush();
	return 0;
}

int main(void)
{
	limits(0);
	limits(3 * MB);
	limits(64 * MB);
	other_ways();
	for (int threads = 1; threads <= 4; threads += 3) {
		pthread_t t[4];
		for (int i = 0; i < threads; i++) pthread_create(&t[i], 0, work, (void *)(uintptr_t)(i + threads));
		for (int i = 0; i < threads; i++) pthread_join(t[i], 0);
		for (int i = 0; i < 256; i++) if (shared[i].p) { look(&shared[i], shared[i].n); __cache_free(shared[i].p); shared[i].p = 0; }
		__cache_flush();
		CHECK(out == 0, "%zu bytes are left after %d threads", out, threads);
	}
	/* the same block twice */
	pid_t child = fork();
	if (!child) { void *p = __cache_malloc(50); __cache_free(p); __cache_free(p); _exit(0); }
	int status;
	waitpid(child, &status, 0);
	CHECK(WIFSIGNALED(status), "a block could be freed twice");
	puts("cache: limits, contents and threads are right");
	return 0;
}
