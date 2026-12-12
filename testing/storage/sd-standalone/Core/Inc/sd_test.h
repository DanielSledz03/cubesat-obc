#ifndef SD_STANDALONE_TEST_H
#define SD_STANDALONE_TEST_H

#include <stdint.h>

#define SD_DIAG_MAGIC   0x53445453UL /* "SDTS" */
#define SD_DIAG_VERSION 1UL

typedef enum {
  SD_STAGE_BOOT = 1,
  SD_STAGE_POWER_ON,
  SD_STAGE_POWER_WAIT,
  SD_STAGE_HAL_INIT,
  SD_STAGE_BUS_WIDTH,
  SD_STAGE_SECTOR0_READ,
  SD_STAGE_FATFS_MOUNT,
  SD_STAGE_FILE_CREATE,
  SD_STAGE_FILE_WRITE,
  SD_STAGE_FILE_SYNC,
  SD_STAGE_FILE_CLOSE,
  SD_STAGE_FILE_REOPEN,
  SD_STAGE_FILE_READ,
  SD_STAGE_CONTENT_VERIFY,
  SD_STAGE_VERIFY_CLOSE,
  SD_STAGE_PASS
} sd_test_stage_t;

/* Fixed 20-word RAM ABI. Read it with OpenOCD's "mdw <address> 20". */
typedef struct {
  uint32_t magic;              /*  0 */
  uint32_t version;            /*  1 */
  uint32_t bus_width;          /*  2: 1 or 4 */
  uint32_t stage;              /*  3: sd_test_stage_t */
  uint32_t result;             /*  4: 0=running, 1=pass, 0x80000000|stage=fail */
  uint32_t hal_status;         /*  5: HAL_StatusTypeDef */
  uint32_t hal_sd_error;       /*  6: HAL SD ErrorCode */
  uint32_t fatfs_result;       /*  7: FRESULT or 0xffffffff before FatFS */
  uint32_t bytes_written;      /*  8 */
  uint32_t bytes_read;         /*  9 */
  uint32_t expected_length;    /* 10 */
  uint32_t content_match;      /* 11: 1 only after successful verification */
  uint32_t sector0_word0;      /* 12: read-only snapshot */
  uint32_t card_type;          /* 13 */
  uint32_t card_version;       /* 14 */
  uint32_t card_class;         /* 15 */
  uint32_t card_log_blocks;    /* 16 */
  uint32_t card_block_size;    /* 17 */
  uint32_t run_count;          /* 18: remains 1 */
  uint32_t sd_power_high;      /* 19: sampled PA15 output state */
} sd_test_diag_t;

extern volatile sd_test_diag_t sd_test_diag;

#endif
