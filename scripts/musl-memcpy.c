/* Added by scripts/package.sh to the musl that is linked into the static Linux program for x86-64, in the place of its own memcpy.
 *
 * musl's starts a `rep movsq` for every copy, which costs some thirty cycles before the first byte and is made for long blocks. Of
 * the copies that pdfblood asks for, four in ten to nine in ten have 16 bytes at most, and nearly all less than 512. This one
 * takes them in blocks of 16 bytes, which every x86-64 processor has, and in blocks that lie over each other where a length is no
 * multiple of that. For arm64 musl has a good one. */

#include <stddef.h>
#include <stdint.h>

typedef uint8_t __attribute__((vector_size(16))) v16;
typedef v16 __attribute__((may_alias, aligned(1))) any16;
typedef uint64_t __attribute__((may_alias, aligned(1))) any8;
typedef uint32_t __attribute__((may_alias, aligned(1))) any4;

#define V(p) (*(any16 *)(p))
#define Q(p) (*(any8 *)(p))
#define D(p) (*(any4 *)(p))

/* From here on the processor's own copy is as fast. */
#define LONG 2048

/* musl's memmove comes here too, when `to` is below `from` or the two are apart. So nothing is written before all that it may
 * cover has been read. */
__attribute__((visibility("hidden"))) void *__memcpy_fwd(void *to, const void *from, size_t n)
{
	unsigned char *d = to;
	const unsigned char *s = from;
	if (n <= 16) {
		if (n >= 8) {
			uint64_t a = Q(s), z = Q(s + n - 8);
			Q(d) = a; Q(d + n - 8) = z;
		} else if (n >= 4) {
			uint32_t a = D(s), z = D(s + n - 4);
			D(d) = a; D(d + n - 4) = z;
		} else if (n) {
			unsigned char a = s[0], b = s[n / 2], z = s[n - 1];
			d[0] = a; d[n / 2] = b; d[n - 1] = z;
		}
		return to;
	}
	v16 a = V(s), z = V(s + n - 16);
	if (n <= 32) {
		V(d) = a; V(d + n - 16) = z;
		return to;
	}
	if (n >= LONG && (uintptr_t)s - (uintptr_t)d >= n) {
		/* from the first full 16 bytes of `to` on */
		size_t skip = 16 - ((uintptr_t)d & 15), words = (n - skip) / 8;
		V(d) = a;
		d += skip; s += skip;
		__asm__ volatile("rep movsq" : "+D"(d), "+S"(s), "+c"(words) : : "memory");
		V((unsigned char *)to + n - 16) = z;
		return to;
	}
	/* blocks of 32 as long as more than that is left, and then the last 32, which were read at the start */
	v16 y = V(s + n - 32);
	unsigned char *last = d + n - 32;
	do {
		v16 p = V(s), q = V(s + 16);
		V(d) = p; V(d + 16) = q;
		d += 32; s += 32;
	} while (d < last);
	V(last) = y; V(last + 16) = z;
	return to;
}

void *memcpy(void *restrict, const void *restrict, size_t) __attribute__((alias("__memcpy_fwd")));
