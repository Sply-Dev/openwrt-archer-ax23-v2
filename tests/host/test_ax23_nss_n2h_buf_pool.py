#!/usr/bin/env python3
"""Host harness for nss_n2h extra pbuf pool configuration (mocks only).

Compiles nss_n2h_bufs_cfg_callback(), nss_n2h_buf_pool_cfg() and the core0
sysctl handler, extracted from the vendored pinned nss_n2h.c with
research/wifi-nss-ref-b/nss-drv-ports/0999-*.patch applied, against a mock
of the kernel and NSS APIs. The mock firmware tracks page ownership: freeing
a page the firmware still owns, or handing it an unmapped address, is a
violation.

AX23_N2H_UNPATCHED=1 runs the same tests on the unpatched function (the
negative control: the safety tests must fail there).
"""
import errno
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests/fixtures/nss-n2h/nss_n2h.c"
FIXTURE_SHA256 = "96802e4c239206df73494dae1cf0d285e3570630b10de175ba559c6a1334c3b1"
PATCH = next((ROOT / "research/wifi-nss-ref-b/nss-drv-ports").glob("0999-*nss_n2h*.patch"))
UNPATCHED = os.environ.get("AX23_N2H_UNPATCHED") == "1"

MOCK = r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdbool.h>
#include <errno.h>
typedef uintptr_t nss_ptr_t;
typedef uint64_t dma_addr_t;
#define PAGE_SIZE 4096
#define ALIGN(x, a) ((((x) + (a) - 1) / (a)) * (a))
#define MAX_PAGES_PER_MSG 32
#define NSS_CONN_CFG_TIMEOUT 6000
#define NSS_N2H_MAX_BUF_POOL_SIZE (1024 * 1024 * 20)
#define NSS_N2H_INTERFACE 1
#define NSS_METADATA_TYPE_N2H_ADD_BUF_POOL 7
#define NSS_CORE_STATE_INITIALIZED 2
#define KERN_INFO ""
#define unlikely(x) (x)
#define __user
#define printk(...) do { } while (0)
#define nss_warning(...) do { } while (0)
#define nss_info(...) do { } while (0)
#define nss_assert(c) do { if (!(c)) abort(); } while (0)
#define BUG_ON(c) do { if (c) { violation("BUG_ON"); exit(3); } } while (0)
#define kmemleak_not_leak(p) do { } while (0)
#define msecs_to_jiffies(m) (m)
#define DMA_TO_DEVICE 1
#define GFP_ATOMIC 1
#define GFP_KERNEL 2
typedef int nss_core_id_t;
enum { NSS_CORE_0, NSS_CORE_1, NSS_CORE_MAX };
typedef enum { NSS_TX_SUCCESS, NSS_TX_FAILURE, NSS_TX_FAILURE_QUEUE, NSS_TX_FAILURE_NOT_READY } nss_tx_status_t;
enum { NSS_SUCCESS, NSS_FAILURE };
enum { NSS_CMN_RESPONSE_ACK = 1, NSS_CMN_RESPONSE_EMSG = 4 };
struct nss_ctx_instance { int state; void *dev; unsigned int buf_sz_allocated; };
struct nss_top_instance { struct nss_ctx_instance nss[2]; };
static struct nss_top_instance nss_top_main;
struct nss_n2h_buf_pool { uint32_t nss_buf_page_size; uint32_t nss_buf_num_pages;
	uint32_t nss_buf_pool_addr[MAX_PAGES_PER_MSG]; nss_ptr_t nss_buf_pool_vaddr[MAX_PAGES_PER_MSG]; };
struct nss_cmn_msg { int type; int len; void *cb; void *app_data; int response; int error; };
struct nss_n2h_msg { struct nss_cmn_msg cm; union { struct nss_n2h_buf_pool buf_pool; char pad[4096]; } msg; };
struct semaphore { int count; };
struct completion { int done; };
struct nss_n2h_cfg_pvt { struct semaphore sem; struct completion complete; int response; };
struct ctl_table { int dummy; };

static int sem_depth;
static void down(struct semaphore *s) { if (s->count-- <= 0) violation_sem(); sem_depth++; }
static void up(struct semaphore *s) { s->count++; sem_depth--; }
static void complete(struct completion *c) { c->done++; }
static void reinit_completion(struct completion *c) { c->done = 0; }

/* mock firmware */
enum mode { ACK, NACK, TXFAIL, TIMEOUT };
static enum mode modes[64]; static int nmodes, nsent;
static void *owned[4096]; static int nowned;
static void *pages[4096]; static int npages; /* page allocations not yet freed */
static int maps, unmaps, frees, violations, allocs, fail_alloc_at = -1, fail_map_at = -1;
static struct nss_n2h_msg *pending_nack; /* a timed-out batch the firmware answers late */
static void violation(const char *w) { violations++; fprintf(stderr, "VIOLATION %s\n", w); }
static void violation_sem(void) { violation("semaphore taken twice"); }
static int is_owned(void *p) { for (int i = 0; i < nowned; i++) if (owned[i] == p) return i; return -1; }
static void *kzalloc(size_t n, int gfp) {
	if (n == PAGE_SIZE && gfp == GFP_ATOMIC && sem_depth) { /* GFP_ATOMIC under a sleeping lock is allowed, just noted */ }
	void *p;
	if (n == PAGE_SIZE && allocs++ == fail_alloc_at) return NULL;
	p = calloc(1, n);
	if (n == PAGE_SIZE) pages[npages++] = p;
	return p;
}
static void kfree(void *p) {
	if (!p) return;
	if (is_owned(p) >= 0) violation("freed a page the firmware owns");
	for (int i = 0; i < npages; i++) if (pages[i] == p) { pages[i] = pages[--npages]; frees++; }
	free(p);
}
#define DMA_BAD 0xffffffffu
static dma_addr_t dma_map_single(void *d, void *p, size_t n, int dir) {
	(void)d; (void)n; (void)dir;
	if (maps++ == fail_map_at) return DMA_BAD;
	return (dma_addr_t)(uint32_t)(uintptr_t)p | 1;
}
static int dma_mapping_error(void *d, dma_addr_t a) { (void)d; return a == DMA_BAD; }
static void dma_unmap_single(void *d, dma_addr_t a, size_t n, int dir) { (void)d; (void)a; (void)n; (void)dir; unmaps++; }

static void nss_n2h_msg_init(struct nss_n2h_msg *m, int ifn, int type, int len, void *cb, void *app) {
	(void)ifn; m->cm.type = type; m->cm.len = len; m->cm.cb = cb; m->cm.app_data = app; }
static void nss_n2h_bufs_cfg_callback(void *app_data, struct nss_n2h_msg *nnm);
static void deliver(struct nss_n2h_msg *m, int resp) {
	m->cm.response = resp;
	if (resp != NSS_CMN_RESPONSE_ACK)
		for (uint32_t i = 0; i < m->msg.buf_pool.nss_buf_num_pages; i++) {
			int k = is_owned((void *)m->msg.buf_pool.nss_buf_pool_vaddr[i]);
			if (k >= 0) owned[k] = owned[--nowned];
		}
	((void (*)(void *, struct nss_n2h_msg *))m->cm.cb)(m->cm.app_data, m);
}
static nss_tx_status_t nss_n2h_tx_msg(struct nss_ctx_instance *ctx, struct nss_n2h_msg *m) {
	(void)ctx;
	enum mode md = nsent < nmodes ? modes[nsent] : ACK;
	nsent++;
	if (pending_nack) { /* the late answer to the lost batch arrives now */
		deliver(pending_nack, NSS_CMN_RESPONSE_EMSG); free(pending_nack); pending_nack = NULL; }
	if (md == TXFAIL) return NSS_TX_FAILURE;
	for (uint32_t i = 0; i < m->msg.buf_pool.nss_buf_num_pages; i++) {
		if (m->msg.buf_pool.nss_buf_pool_addr[i] == DMA_BAD) violation("unmapped address sent to firmware");
		owned[nowned++] = (void *)m->msg.buf_pool.nss_buf_pool_vaddr[i];
	}
	if (md == ACK) deliver(m, NSS_CMN_RESPONSE_ACK);
	else if (md == NACK) deliver(m, NSS_CMN_RESPONSE_EMSG);
	else { pending_nack = malloc(sizeof(*m)); memcpy(pending_nack, m, sizeof(*m)); }
	return NSS_TX_SUCCESS;
}
static unsigned long wait_for_completion_timeout(struct completion *c, unsigned long t) {
	(void)t; if (c->done > 0) { c->done--; return 1; } return 0; }

static int sysctl_value;
static int proc_dointvec(const struct ctl_table *t, int w, void *b, size_t *l, loff_t *p);
"""

MAIN = r"""
static int proc_dointvec(const struct ctl_table *t, int w, void *b, size_t *l, loff_t *p) {
	(void)t; (void)b; (void)l; (void)p; if (w) nss_n2h_core0_add_buf_pool_size = sysctl_value; return 0; }

int main(int argc, char **argv) {
	struct nss_ctx_instance *ctx = &nss_top_main.nss[0];
	int pages = atoi(argv[1]), calls = atoi(argv[3]), ret = 0;
	ctx->state = NSS_CORE_STATE_INITIALIZED;
	nss_n2h_bufcp[0].sem.count = 1;
	fail_alloc_at = atoi(argv[4]); fail_map_at = atoi(argv[5]);
	for (char *m = argv[2]; *m; m++)
		modes[nmodes++] = *m == 'A' ? ACK : *m == 'N' ? NACK : *m == 'F' ? TXFAIL : TIMEOUT;
	for (int c = 0; c < calls; c++) {
		size_t len = 4; loff_t pos = 0;
		sysctl_value = pages * PAGE_SIZE;
		ret = nss_n2h_buf_cfg_core0_handler(NULL, 1, NULL, &len, &pos);
		printf("call%d ret=%d\n", c, ret);
	}
	printf("allocated=%u maps=%d unmaps=%d frees=%d owned=%d violations=%d sent=%d sem=%d\n",
	       ctx->buf_sz_allocated, maps, unmaps, frees, nowned, violations, nsent, nss_n2h_bufcp[0].sem.count);
	return 0;
}
"""


def extract(src: str) -> str:
    """The callback, the buffer pool code and the core0 handler, in file order."""
    cb = re.search(r"static void nss_n2h_bufs_cfg_callback\(.*?\n}\n", src, re.S).group(0)
    start = src.index("static inline void nss_n2h_buf_pool_free") if UNPATCHED else src.index(
        "static bool nss_n2h_buf_pool_wedged")
    pool = src[start:src.index("/*\n * nss_mitigation_handler()")]
    handler = re.search(r"static int nss_n2h_buf_cfg_core0_handler\(.*?\n}\n", src, re.S).group(0)
    return cb + pool + handler


class N2hBufPool(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="ax23-n2h-"))
        data = FIXTURE.read_bytes()
        assert hashlib.sha256(data).hexdigest() == FIXTURE_SHA256, "fixture checksum"
        work = cls.tmp / "nss_n2h.c"
        work.write_bytes(data)
        if not UNPATCHED:
            subprocess.run(["patch", "-s", "-p1", "-d", str(cls.tmp)], stdin=PATCH.open("rb"), check=True)
        body = extract(work.read_text())
        prog = cls.tmp / "t.c"
        prog.write_text("static void violation(const char *w);\nstatic void violation_sem(void);\n" + MOCK
                        + "static struct nss_n2h_cfg_pvt nss_n2h_bufcp[NSS_CORE_MAX];\n"
                        + "static int nss_n2h_core0_add_buf_pool_size;\n"
                        + body.replace("const struct ctl_table *ctl, int write, void __user *buffer",
                                       "const struct ctl_table *ctl, int write, void *buffer") + MAIN)
        r = subprocess.run(["cc", "-std=gnu11", "-w", "-o", str(cls.tmp / "t"), str(prog)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def run_case(self, pages, modes, calls=1, fail_alloc=-1, fail_map=-1):
        r = subprocess.run([str(self.tmp / "t"), str(pages), modes or "-", str(calls), str(fail_alloc), str(fail_map)],
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 3, "BUG_ON fired: " + r.stderr)
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.split("\n")
        rets = [int(l.split("ret=")[1]) for l in lines if l.startswith("call")]
        stats = dict(kv.split("=") for kv in lines[-2].split())
        return rets, {k: int(v) for k, v in stats.items()}

    def test_ack_adds_whole_pool(self):
        rets, st = self.run_case(100, "AAAA")
        self.assertEqual(rets, [0])
        self.assertEqual(st["allocated"], 100 * 4096)
        self.assertEqual((st["owned"], st["frees"], st["violations"], st["sem"]), (100, 0, 0, 1))

    def test_second_write_refused(self):
        rets, st = self.run_case(40, "AAAA", calls=2)
        self.assertEqual(rets[0], 0)
        self.assertEqual(rets[1], -errno.EPERM)
        self.assertEqual(st["owned"], 40)

    def test_nack_unmaps_and_fails(self):
        rets, st = self.run_case(40, "AN")
        self.assertEqual(rets, [-errno.EIO])
        self.assertEqual(st["unmaps"], 8)  # the 8 NACKed pages of batch 2
        self.assertEqual(st["owned"], 32)  # batch 1 stays with the firmware
        self.assertEqual((st["violations"], st["sem"]), (0, 1))

    def test_send_failure_unmaps_and_fails(self):
        rets, st = self.run_case(10, "F")
        self.assertEqual(rets, [-errno.EIO])
        self.assertEqual((st["unmaps"], st["frees"], st["owned"], st["violations"]), (10, 10, 0, 0))

    def test_timeout_leaves_pages_and_wedges(self):
        rets, st = self.run_case(10, "TA", calls=2)
        self.assertEqual(rets[0], -errno.ETIMEDOUT)
        self.assertEqual(rets[1], -errno.EIO)
        self.assertEqual(st["sent"], 1, "no request after a timeout")
        self.assertEqual((st["violations"], st["sem"]), (0, 1))

    def test_late_nack_after_timeout_never_frees_firmware_pages(self):
        # A batch times out and the write fails; the user writes again. The
        # lost batch's NACK arrives while the retry's batch is in flight
        # and still unanswered: it must not be taken as the retry's answer.
        rets, st = self.run_case(10, "TT", calls=2)
        self.assertEqual(st["violations"], 0)
        self.assertTrue(all(r < 0 for r in rets), rets)

    def test_first_page_alloc_failure_is_an_error(self):
        rets, st = self.run_case(10, "A", fail_alloc=0)
        self.assertEqual(rets, [-errno.ENOMEM])
        self.assertEqual((st["owned"], st["violations"], st["sent"]), (0, 0, 0))

    def test_dma_mapping_error_never_reaches_firmware(self):
        rets, st = self.run_case(10, "A", fail_map=3)
        self.assertEqual(rets, [-errno.ENOMEM])
        self.assertEqual((st["violations"], st["sent"], st["unmaps"]), (0, 0, 3))

    def test_failure_is_a_negative_errno(self):
        for modes in ("F", "N", "T"):
            rets, _ = self.run_case(4, modes)
            self.assertLess(rets[0], 0, modes)


class StageStep3b(unittest.TestCase):
    """tools/stage-wifi-nss-ref-b.sh step 3b copies the nss-drv ports only into
    the pinned feed checkout inside the tree."""
    src = (ROOT / "tools/stage-wifi-nss-ref-b.sh").read_text()
    step = src[src.index("# 3b. AX23 qca-nss-drv ports"):src.index("# 4. Kernel")]

    def run_step(self, core, head):
        sh = (f'set -eu\ncore="{core}"\nhere="{ROOT}/research/wifi-nss-ref-b"\n'
              f'git() {{ echo {head}; }}\n' + self.step)
        return subprocess.run(["sh", "-c", sh], capture_output=True, text=True)

    def test_pinned_feed_gets_the_port(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "feeds/nss/qca-nss-drv/patches").mkdir(parents=True)
            r = self.run_step(d, "dfbcb50228166ce3d4a4b30ca9716ee48c5f97ab")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual([p.name for p in (Path(d) / "feeds/nss/qca-nss-drv/patches").iterdir()], [PATCH.name])

    def test_other_feed_commit_refused(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "feeds/nss/qca-nss-drv/patches").mkdir(parents=True)
            r = self.run_step(d, "0" * 40)
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual(list((Path(d) / "feeds/nss/qca-nss-drv/patches").iterdir()), [])

    def test_linked_feed_refused(self):
        with tempfile.TemporaryDirectory() as d:
            shared = Path(d) / "shared"
            (shared / "qca-nss-drv/patches").mkdir(parents=True)
            (Path(d) / "feeds").mkdir()
            (Path(d) / "feeds/nss").symlink_to(shared)
            r = self.run_step(d, "dfbcb50228166ce3d4a4b30ca9716ee48c5f97ab")
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual(list((shared / "qca-nss-drv/patches").iterdir()), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
