# Standalone GCC build based on the CubeIDE Debug target.
.DEFAULT_GOAL := all
CROSS_COMPILE ?= arm-none-eabi-
CC := $(CROSS_COMPILE)gcc
BUILD := build
TARGET := $(BUILD)/SilesiaSat1_OBC
HAL := Drivers/STM32L4xx_HAL_Driver
CMSIS := Drivers/CMSIS
FATFS := Middlewares/FatFs
IDE := STM32CubeIDE
LINKER := $(IDE)/STM32L452RCTX_FLASH.ld
STARTUP := $(IDE)/Application/User/Startup/startup_stm32l452rctx.s

CPU_FLAGS := -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard
CPPFLAGS += -DDEBUG -DUSE_HAL_DRIVER -DSTM32L452xx
CPPFLAGS += -ICore/Inc -I$(FATFS) -I$(HAL)/Inc -I$(HAL)/Inc/Legacy
CPPFLAGS += -I$(CMSIS)/Include -I$(CMSIS)/Device/ST/STM32L4xx/Include
CFLAGS += $(CPU_FLAGS) -std=gnu11 -O0 -g3 -Wall -ffunction-sections -fdata-sections
LDFLAGS += $(CPU_FLAGS) -T$(LINKER) --specs=nano.specs --specs=nosys.specs
LDFLAGS += -Wl,--gc-sections,-Map,$(TARGET).map -static

HAL_MODULES := hal hal_adc hal_adc_ex hal_can hal_cortex hal_dma hal_dma_ex hal_exti
HAL_MODULES += hal_flash hal_flash_ex hal_flash_ramfunc hal_gpio hal_i2c hal_i2c_ex
HAL_MODULES += hal_mmc hal_mmc_ex hal_pwr hal_pwr_ex hal_rcc hal_rcc_ex hal_sd hal_sd_ex hal_uart hal_uart_ex ll_sdmmc
SOURCES := $(wildcard Core/Src/*.c) $(FATFS)/ff.c
SOURCES += $(IDE)/Application/User/Core/syscalls.c $(IDE)/Application/User/Core/sysmem.c
SOURCES += $(addprefix $(HAL)/Src/stm32l4xx_,$(addsuffix .c,$(HAL_MODULES)))
OBJECTS := $(addprefix $(BUILD)/,$(SOURCES:.c=.o)) $(BUILD)/startup.o

.PHONY: all clean
all: $(TARGET).elf $(TARGET).hex $(TARGET).bin

$(TARGET).elf: $(OBJECTS) $(LINKER)
	$(CC) $(LDFLAGS) $(OBJECTS) -o $@
	$(CROSS_COMPILE)size $@

$(TARGET).hex: $(TARGET).elf
	$(CROSS_COMPILE)objcopy -O ihex $< $@

$(TARGET).bin: $(TARGET).elf
	$(CROSS_COMPILE)objcopy -O binary $< $@

$(BUILD)/%.o: %.c
	@mkdir -p $(@D)
	$(CC) $(CPPFLAGS) $(CFLAGS) -MMD -MP -c $< -o $@

$(BUILD)/startup.o: $(STARTUP)
	@mkdir -p $(@D)
	$(CC) $(CPU_FLAGS) -c $< -o $@

clean:
	rm -rf $(BUILD)

-include $(OBJECTS:.o=.d)
