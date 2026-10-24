# Сборка прошивок STM32F103C8 для Proteus: make  ->  build/*.hex
CC      = arm-none-eabi-gcc
OBJCOPY = arm-none-eabi-objcopy
SIZE    = arm-none-eabi-size

CFLAGS  = -mcpu=cortex-m3 -mthumb -O0 -g -Wall -Wextra -std=c11 \
          -DSTM32F103xB -Icompat -Icmsis
LDFLAGS = -mcpu=cortex-m3 -mthumb -TSTM32F103C8_FLASH.ld \
          --specs=nano.specs -Wl,--gc-sections -Wl,--no-warn-rwx-segments

COMMON  = cmsis/startup_stm32f103xb.s cmsis/system_stm32f1xx.c
TARGETS = PR4_STM32_BASE PR4_STM32_V05 PR4_STM32_V05_DIAG PR4_STM32_IRQ PR4_STM32_IRQ_STALL

all: $(TARGETS:%=build/%.hex)

build/PR4_STM32_BASE.elf: src/main_base.c $(COMMON)
build/PR4_STM32_V05.elf: src/main_v05.c $(COMMON)
build/PR4_STM32_V05_DIAG.elf: src/main_v05.c $(COMMON)
build/PR4_STM32_V05_DIAG.elf: CFLAGS += -DDIAG_PA9_GPIO
build/PR4_STM32_IRQ.elf: src/main_irq.c $(COMMON)
build/PR4_STM32_IRQ_STALL.elf: src/main_irq.c $(COMMON)
build/PR4_STM32_IRQ_STALL.elf: CFLAGS += -DSTALL_LOOPS=20000UL

build/%.elf:
	@mkdir -p build
	$(CC) $(CFLAGS) $(LDFLAGS) $^ -o $@ -Wl,-Map=$(@:.elf=.map)
	$(SIZE) $@

build/%.hex: build/%.elf
	$(OBJCOPY) -O ihex $< $@

clean:
	rm -rf build

.PHONY: all clean
