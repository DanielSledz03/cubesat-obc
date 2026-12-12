PROJECT := SD_Standalone_Test
PREFIX ?= arm-none-eabi
CC := $(PREFIX)-gcc
OBJCOPY := $(PREFIX)-objcopy
OBJDUMP := $(PREFIX)-objdump
SIZE := $(PREFIX)-size
NM := $(PREFIX)-nm

VARIANT ?= 4bit
SD_BUS_WIDTH ?= 4
BUILD_DIR := build/$(VARIANT)
TARGET := $(BUILD_DIR)/$(PROJECT)_$(VARIANT)

CPU_FLAGS := -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard
DEFINES := -DUSE_HAL_DRIVER -DSTM32L452xx -DSD_BUS_WIDTH=$(SD_BUS_WIDTH)
INCLUDES := \
	-ICore/Inc \
	-IMiddlewares/FatFs \
	-IDrivers/STM32L4xx_HAL_Driver/Inc \
	-IDrivers/STM32L4xx_HAL_Driver/Inc/Legacy \
	-IDrivers/CMSIS/Device/ST/STM32L4xx/Include \
	-IDrivers/CMSIS/Include
CFLAGS := $(CPU_FLAGS) $(DEFINES) $(INCLUDES) -std=gnu11 -O0 -g3 \
	-ffunction-sections -fdata-sections -Wall -Wextra -Werror \
	-fstack-usage -MMD -MP --specs=nano.specs
ASFLAGS := $(CPU_FLAGS) $(DEFINES) $(INCLUDES) -x assembler-with-cpp -g3
LDFLAGS := $(CPU_FLAGS) -TSTM32CubeIDE/STM32L452RCTX_FLASH.ld \
	--specs=nosys.specs --specs=nano.specs -Wl,-Map=$(TARGET).map,--cref \
	-Wl,--gc-sections -static -Wl,--start-group -lc -lm -Wl,--end-group

C_SOURCES := \
	Core/Src/main.c \
	Core/Src/sd_diskio.c \
	Core/Src/stm32l4xx_hal_msp.c \
	Core/Src/stm32l4xx_it.c \
	Core/Src/system_stm32l4xx.c \
	Middlewares/FatFs/ff.c \
	STM32CubeIDE/Application/User/Core/syscalls.c \
	STM32CubeIDE/Application/User/Core/sysmem.c \
	Drivers/STM32L4xx_HAL_Driver/Src/stm32l4xx_hal.c \
	Drivers/STM32L4xx_HAL_Driver/Src/stm32l4xx_hal_cortex.c \
	Drivers/STM32L4xx_HAL_Driver/Src/stm32l4xx_hal_flash.c \
	Drivers/STM32L4xx_HAL_Driver/Src/stm32l4xx_hal_flash_ex.c \
	Drivers/STM32L4xx_HAL_Driver/Src/stm32l4xx_hal_gpio.c \
	Drivers/STM32L4xx_HAL_Driver/Src/stm32l4xx_hal_pwr.c \
	Drivers/STM32L4xx_HAL_Driver/Src/stm32l4xx_hal_pwr_ex.c \
	Drivers/STM32L4xx_HAL_Driver/Src/stm32l4xx_hal_rcc.c \
	Drivers/STM32L4xx_HAL_Driver/Src/stm32l4xx_hal_rcc_ex.c \
	Drivers/STM32L4xx_HAL_Driver/Src/stm32l4xx_hal_sd.c \
	Drivers/STM32L4xx_HAL_Driver/Src/stm32l4xx_hal_sd_ex.c \
	Drivers/STM32L4xx_HAL_Driver/Src/stm32l4xx_hal_uart.c \
	Drivers/STM32L4xx_HAL_Driver/Src/stm32l4xx_hal_uart_ex.c \
	Drivers/STM32L4xx_HAL_Driver/Src/stm32l4xx_ll_sdmmc.c
ASM_SOURCES := STM32CubeIDE/Application/User/Startup/startup_stm32l452rctx.s

C_OBJECTS := $(addprefix $(BUILD_DIR)/obj/,$(C_SOURCES:.c=.o))
ASM_OBJECTS := $(addprefix $(BUILD_DIR)/obj/,$(ASM_SOURCES:.s=.o))
OBJECTS := $(C_OBJECTS) $(ASM_OBJECTS)
DEPS := $(C_OBJECTS:.o=.d)

.PHONY: all 4bit 1bit build-one clean

all: 4bit 1bit

4bit:
	$(MAKE) VARIANT=4bit SD_BUS_WIDTH=4 build-one

1bit:
	$(MAKE) VARIANT=1bit SD_BUS_WIDTH=1 build-one

build-one: $(TARGET).elf $(TARGET).bin $(TARGET).hex $(TARGET).list $(TARGET).symbols
	$(SIZE) $(TARGET).elf

$(TARGET).elf: $(OBJECTS) STM32CubeIDE/STM32L452RCTX_FLASH.ld
	@mkdir -p $(dir $@)
	$(CC) $(OBJECTS) $(LDFLAGS) -o $@

$(TARGET).bin: $(TARGET).elf
	$(OBJCOPY) -O binary $< $@

$(TARGET).hex: $(TARGET).elf
	$(OBJCOPY) -O ihex $< $@

$(TARGET).list: $(TARGET).elf
	$(OBJDUMP) -h -S $< > $@

$(TARGET).symbols: $(TARGET).elf
	$(NM) -n $< > $@

$(BUILD_DIR)/obj/%.o: %.c
	@mkdir -p $(dir $@)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD_DIR)/obj/%.o: %.s
	@mkdir -p $(dir $@)
	$(CC) $(ASFLAGS) -c $< -o $@

clean:
	rm -rf build

-include $(DEPS)
