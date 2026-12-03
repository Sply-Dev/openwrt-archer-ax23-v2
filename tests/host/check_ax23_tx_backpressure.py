#!/usr/bin/env python3
"""Exercise the prepared TXQ admission and completion-wake code under load."""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile

from check_ax23_tx_resources import extract


STUBS = r"""
#include <assert.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef uint8_t u8;
#define IEEE80211_NUM_ACS 4
struct work_struct { atomic_bool queued; };
struct ath11k_base { unsigned long dev_flags; };
struct ath11k {
	struct ath11k_base *ab;
	struct { atomic_int num_tx_pending; } dp;
	pthread_mutex_t txq_lock;
	struct work_struct txq_resume_work;
	bool txq_enabled;
	atomic_bool txq_blocked;
	u8 txq_resume_ac;
	unsigned int resumed_acs;
};
#define container_of(p, type, field) ((type *)((char *)(p) - offsetof(type, field)))
#define READ_ONCE(p) atomic_load(&(p))
#define WRITE_ONCE(p, val) atomic_store(&(p), (val))
#define atomic_read(p) atomic_load(p)
#define spin_lock_bh(p) assert(!pthread_mutex_lock(p))
#define spin_unlock_bh(p) assert(!pthread_mutex_unlock(p))
#define ATH11K_FLAG_CRASH_FLUSH 0
#define test_bit(bit, p) (*(p) & (1UL << (bit)))
#define schedule_work(p) atomic_store(&(p)->queued, true)
static atomic_int *inject_pending;
static void ath11k_mac_txq_run(struct ath11k *ar, u8 ac)
{
	ar->resumed_acs |= 1U << ac;
}

static void smp_mb(void)
{
	if (inject_pending) {
		/* All completions ran between observing high and rechecking. */
		atomic_store(inject_pending, 0);
		inject_pending = NULL;
	}
	atomic_thread_fence(memory_order_seq_cst);
}
"""

CHECKS = r"""
enum { IDR_LIMIT = 4094, SUBMISSIONS = 2300 };
static struct ath11k_base ab;
static struct ath11k radio = {
	.ab = &ab, .txq_lock = PTHREAD_MUTEX_INITIALIZER, .txq_enabled = true,
};
static atomic_int full, rejected, peak, failures;
static bool stock;

static void *producer(void *arg)
{
	struct ath11k *ar = arg;
	for (int i = 0; i < SUBMISSIONS; i++) {
		spin_lock_bh(&ar->txq_lock);
		if (!stock && !ath11k_mac_txq_can_dequeue(ar)) {
			atomic_fetch_add(&rejected, 1);
		} else if (i % 79 == 0) {
			/* Mapping or allocation failed before publication. */
			atomic_fetch_add(&failures, 1);
		} else if (atomic_load(&ar->dp.num_tx_pending) == IDR_LIMIT) {
			atomic_fetch_add(&full, 1);
		} else {
			int pending = atomic_fetch_add(&ar->dp.num_tx_pending, 1) + 1;
			if (pending > atomic_load(&peak))
				atomic_store(&peak, pending);
		}
		spin_unlock_bh(&ar->txq_lock);
	}
	return NULL;
}

static void *complete_all(void *arg)
{
	struct ath11k *ar = arg;
	while (atomic_load(&ar->dp.num_tx_pending)) {
		atomic_fetch_sub(&ar->dp.num_tx_pending, 1);
		ath11k_mac_txq_release(ar);
	}
	return NULL;
}

int main(int argc, char **argv)
{
	pthread_t p1, p2, completion;
	stock = argc > 1;
	for (int cycle = 0; cycle < 30; cycle++) {
		assert(!pthread_create(&p1, NULL, producer, &radio));
		assert(!pthread_create(&p2, NULL, producer, &radio));
		assert(!pthread_join(p1, NULL) && !pthread_join(p2, NULL));
		if (stock) {
			assert(atomic_load(&full) > 0 && atomic_load(&peak) == IDR_LIMIT);
			return 0;
		}
		assert(!atomic_load(&full) && atomic_load(&rejected) > 0);
		assert(atomic_load(&failures) > 0 && atomic_load(&peak) == ATH11K_TXQ_HIGH);
		assert(atomic_load(&radio.txq_blocked));
		assert(!pthread_create(&completion, NULL, complete_all, &radio));
		assert(!pthread_join(completion, NULL));
		assert(atomic_exchange(&radio.txq_resume_work.queued, false));
		radio.resumed_acs = 0;
		ath11k_mac_txq_resume(&radio.txq_resume_work);
		assert(radio.resumed_acs == (1U << IEEE80211_NUM_ACS) - 1);
		assert(ath11k_mac_txq_can_dequeue(&radio));
	}
	atomic_store(&radio.dp.num_tx_pending, ATH11K_TXQ_HIGH);
	inject_pending = &radio.dp.num_tx_pending;
	assert(ath11k_mac_txq_can_dequeue(&radio));
	assert(!atomic_load(&radio.txq_blocked));
	ab.dev_flags = 1;
	assert(!ath11k_mac_txq_can_dequeue(&radio));
	ab.dev_flags = 0;
	assert(ath11k_mac_txq_can_dequeue(&radio));
	radio.txq_enabled = false;
	radio.resumed_acs = 0;
	ath11k_mac_txq_resume(&radio.txq_resume_work);
	assert(!radio.resumed_acs);
	return 0;
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mac_c", type=Path)
    args = parser.parse_args()
    source = args.mac_c.read_text()
    limits = "\n".join(re.findall(r"^#define ATH11K_TXQ_(?:HIGH|LOW)\s+\d+$", source, re.M))
    with tempfile.TemporaryDirectory() as work:
        unit = Path(work, "test.c")
        test = Path(work, "test")
        unit.write_text("\n".join([
            STUBS, limits, extract(source, "ath11k_mac_txq_can_dequeue"),
            extract(source, "ath11k_mac_txq_release"),
            extract(source, "ath11k_mac_txq_resume"), CHECKS,
        ]))
        subprocess.run(["cc", "-std=c11", "-O2", "-pthread", str(unit), "-o", str(test)], check=True)
        subprocess.run([str(test), "ungated"], check=True, timeout=10)
        subprocess.run([str(test)], check=True, timeout=10)
    print("PASS ungated producers exhaust 4094 IDs")
    print("PASS 30 iterations of concurrent overload, delayed completion and wake")
    print("PASS last-completion mark race, enqueue failures and crash guard")


if __name__ == "__main__":
    main()
