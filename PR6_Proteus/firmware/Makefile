# Прошивки ПР6 (R-2R, STM32F103C8): make -> build/*.hex и build/*.elf
# Общая часть: коды 0, 64, 128, 192, 255; вариант 5: коды 95, 152, 226 и пила STEP_MS = 1 мс.
CC      = arm-none-eabi-gcc
OBJCOPY = arm-none-eabi-objcopy
SIZE    = arm-none-eabi-size
CFLAGS  = -mcpu=cortex-m3 -mthumb -O0 -g -Wall -Wextra -std=c11 -DSTM32F103xB -Icompat -Icmsis
LDFLAGS = -mcpu=cortex-m3 -mthumb -TSTM32F103C8_FLASH.ld --specs=nano.specs --specs=nosys.specs -Wl,--gc-sections
COMMON  = cmsis/startup_stm32f103xb.s cmsis/system_stm32f1xx.c

CODES   = 000 064 128 192 255 095 152 226
TARGETS = $(foreach c,$(CODES),build/PR6_code$(c).hex) build/PR6_ramp_1ms.hex

.SECONDARY:
all: $(TARGETS)

build/PR6_code%.elf: src/main.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) -DRUN_RAMP=0U -DTEST_CODE=$(shell echo $* | sed 's/^0*\(.\)/\1/')U $(LDFLAGS) $^ -o $@
build/PR6_ramp_1ms.elf: src/main.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) -DRUN_RAMP=1U -DSTEP_MS=1U $(LDFLAGS) $^ -o $@

build/%.hex: build/%.elf
	$(OBJCOPY) -O ihex $< $@
	@$(SIZE) $< | tail -1

clean:
	rm -rf build
.PHONY: all clean
