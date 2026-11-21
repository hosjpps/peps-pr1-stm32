# Прошивки ЛР № 3 (генератор логических уровней, STM32F100xB): make -> build/*.hex
CC      = arm-none-eabi-gcc
OBJCOPY = arm-none-eabi-objcopy
SIZE    = arm-none-eabi-size
CFLAGS  = -mcpu=cortex-m3 -mthumb -O0 -g -Wall -Wextra -std=c11 -DSTM32F100xB -Icmsis
LDFLAGS = -mcpu=cortex-m3 -mthumb -TSTM32F100XB_FLASH.ld --specs=nano.specs --specs=nosys.specs -Wl,--gc-sections -Wl,--no-warn-rwx-segments
COMMON  = cmsis/startup_stm32f100xb.s cmsis/system_stm32f1xx.c

TARGETS = led_input led_pulldown led_floating bin2dec bin2dec_activelow toggle toggle_naive modes counter bin4
.SECONDARY:
all: $(TARGETS:%=build/LAB3_%.hex)

build/LAB3_led_input.elf: src/led_input.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) $(LDFLAGS) $^ -o $@; $(SIZE) $@
# то же, но подтяжка вниз (ODR0 = 0)
build/LAB3_led_pulldown.elf: src/led_input.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) -DPULL_UP=0 $(LDFLAGS) $^ -o $@
build/LAB3_led_floating.elf: src/led_floating.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) $(LDFLAGS) $^ -o $@; $(SIZE) $@
build/LAB3_bin2dec.elf: src/bin2dec.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) $(LDFLAGS) $^ -o $@; $(SIZE) $@
# вариант для кнопок на GND (нажатие = «0», как в примере методички)
build/LAB3_bin2dec_activelow.elf: src/bin2dec.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) -DACTIVE_LOW=1 $(LDFLAGS) $^ -o $@
build/LAB3_toggle.elf: src/toggle.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) $(LDFLAGS) $^ -o $@; $(SIZE) $@
# опрос без фильтра дребезга: для сравнения
build/LAB3_toggle_naive.elf: src/toggle.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) -DNAIVE $(LDFLAGS) $^ -o $@
build/LAB3_modes.elf: src/modes.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) $(LDFLAGS) $^ -o $@; $(SIZE) $@
build/LAB3_counter.elf: src/counter.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) $(LDFLAGS) $^ -o $@; $(SIZE) $@
build/LAB3_bin4.elf: src/bin4.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) $(LDFLAGS) $^ -o $@; $(SIZE) $@

build/%.hex: build/%.elf
	$(OBJCOPY) -O ihex $< $@

clean:
	rm -rf build

.PHONY: all clean
