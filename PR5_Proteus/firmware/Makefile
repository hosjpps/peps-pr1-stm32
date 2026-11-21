# Прошивки ПР5 (STM32F103C8): make -> build/*.hex
# static_dN - листинг 9.13 с цифрой N; seq - индивидуальная часть варианта 5 (3-1-4-1, 450 мс)
CC      = arm-none-eabi-gcc
OBJCOPY = arm-none-eabi-objcopy
SIZE    = arm-none-eabi-size
CFLAGS  = -mcpu=cortex-m3 -mthumb -O0 -g -Wall -Wextra -std=c11 -DSTM32F103xB -Icompat -Icmsis
LDFLAGS = -mcpu=cortex-m3 -mthumb -TSTM32F103C8_FLASH.ld --specs=nano.specs --specs=nosys.specs -Wl,--gc-sections
COMMON  = cmsis/startup_stm32f103xb.s cmsis/system_stm32f1xx.c

DIGITS  = 0 1 2 3 4 5 6 7 8 9
TARGETS = $(foreach d,$(DIGITS),build/PR5_static_d$(d).hex) build/PR5_seq.hex

.SECONDARY:
all: $(TARGETS)

build/PR5_static_d%.elf: src/main_static.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) -DSTATIC_DIGIT=$*U $(LDFLAGS) $^ -o $@
build/PR5_seq.elf: src/main_seq.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) $(LDFLAGS) $^ -o $@

build/%.hex: build/%.elf
	$(OBJCOPY) -O ihex $< $@
	@$(SIZE) $< | tail -1

clean:
	rm -rf build
.PHONY: all clean
