/* Added by scripts/package.sh to the musl that is linked into the static Linux programs.
 *
 * musl's allocator has one lock for all threads, and takes every block from some kilobytes on from the system and gives it back
 * when it is freed. That is right for small programs. pdfblood frees and asks for blocks of the same sizes page after page, in
 * several threads: with musl alone it took 1.6 times as long, and more threads did not help.
 *
 * So each thread keeps the blocks it frees for its next requests. They are blocks of musl's allocator, asked for in sizes of
 * four steps to each doubling, so its checks still hold for all that goes back to it. What a thread keeps when it ends is lost
 * to the others; the threads of pdfblood end with the program. */

#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <malloc.h>

/* Blocks above 1 MB are rare, and musl grows them without copying. */
#define LARGEST_SHIFT 20
#define LARGEST ((size_t)1 << LARGEST_SHIFT)
/* 8 up to 128 bytes, and four for each doubling after that. */
#define CLASSES (8 + 4 * (LARGEST_SHIFT - 7))
/* What a thread keeps at most. Less makes it slower (2 MB by a tenth), more takes memory for little. */
#define MOST ((size_t)4 << 20)

void *__libc_malloc_impl(size_t);
void *__libc_realloc(void *, size_t);
void __libc_free(void *);

struct block { struct block *next; };

static _Thread_local struct {
	struct block *kept[CLASSES];
	size_t held;
} mine;

/* The class for `n` bytes, and in `size` the bytes that its blocks have. */
static inline unsigned class_of(size_t n, size_t *size)
{
	if (n <= 128) {
		unsigned c = n ? (n - 1) / 16 : 0;
		*size = 16 * (size_t)(c + 1);
		return c;
	}
	unsigned doubling = 63 - __builtin_clzll(n - 1);
	unsigned step = ((n - 1) >> (doubling - 2)) & 3;
	*size = (size_t)(5 + step) << (doubling - 2);
	return 8 + 4 * (doubling - 7) + step;
}

void *__cache_malloc(size_t n)
{
	if (n > LARGEST) return __libc_malloc_impl(n);
	size_t size;
	unsigned c = class_of(n, &size);
	struct block *b = mine.kept[c];
	if (!b) return __libc_malloc_impl(size);
	mine.kept[c] = b->next;
	mine.held -= size;
	return b;
}

void __cache_free(void *p)
{
	if (!p) return;
	size_t n = malloc_usable_size(p), size;
	/* one that musl gave to somebody else, or that is too large */
	unsigned c = n <= LARGEST ? class_of(n, &size) : 0;
	if (n > LARGEST || size != n) {
		__libc_free(p);
		return;
	}
	if (mine.held + size > MOST) {
		/* sizes that nobody asks for any more must not stay: all go, and those in use come back */
		for (unsigned i = 0; i < CLASSES; i++) {
			while (mine.kept[i]) {
				struct block *b = mine.kept[i];
				mine.kept[i] = b->next;
				__libc_free(b);
			}
		}
		mine.held = 0;
	}
	struct block *b = p;
	b->next = mine.kept[c];
	mine.kept[c] = b;
	mine.held += size;
}

void *__cache_realloc(void *p, size_t n)
{
	if (!p) return __cache_malloc(n);
	size_t old = malloc_usable_size(p), size;
	if (old > LARGEST || n > LARGEST) return __libc_realloc(p, n);
	class_of(n, &size);
	if (size == old) return p;
	void *q = __cache_malloc(n);
	if (!q) return 0;
	memcpy(q, p, n < old ? n : old);
	__cache_free(p);
	return q;
}

/* A new block from the system is zero already, and pages of it that are never touched cost nothing. */
int __malloc_allzerop(void *);

void *__cache_calloc(size_t n)
{
	void *p = n > LARGEST ? __libc_malloc_impl(n) : __cache_malloc(n);
	return !p || (n > LARGEST && __malloc_allzerop(p)) ? p : memset(p, 0, n);
}
