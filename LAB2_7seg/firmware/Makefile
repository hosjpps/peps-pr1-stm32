# Прошивки ЛР № 2 (семисегментный индикатор, STM32F100xB): make -> build/*.hex
CC      = arm-none-eabi-gcc
OBJCOPY = arm-none-eabi-objcopy
SIZE    = arm-none-eabi-size
CFLAGS  = -mcpu=cortex-m3 -mthumb -O0 -g -Wall -Wextra -std=c11 -DSTM32F100xB -Icmsis
LDFLAGS = -mcpu=cortex-m3 -mthumb -TSTM32F100XB_FLASH.ld --specs=nano.specs --specs=nosys.specs -Wl,--gc-sections -Wl,--no-warn-rwx-segments
COMMON  = cmsis/startup_stm32f100xb.s cmsis/system_stm32f1xx.c

TARGETS = static_d5 static_d4 static_d7 dynamic dynamic_k2000 switch dot counter counter_carry counter_wrap
.SECONDARY:
all: $(TARGETS:%=build/LAB2_%.hex)

build/LAB2_static_d5.elf: src/static.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) -DDIGIT=5 $(LDFLAGS) $^ -o $@; $(SIZE) $@
build/LAB2_static_d4.elf: src/static.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) -DDIGIT=4 $(LDFLAGS) $^ -o $@
build/LAB2_static_d7.elf: src/static.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) -DDIGIT=7 $(LDFLAGS) $^ -o $@
build/LAB2_dynamic.elf: src/dynamic.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) $(LDFLAGS) $^ -o $@; $(SIZE) $@
# вариант с множителем 2000 из листинга методички: для сравнения времени удержания
build/LAB2_dynamic_k2000.elf: src/dynamic.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) -DDELAY_K=2000U $(LDFLAGS) $^ -o $@
build/LAB2_switch.elf: src/switch.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) $(LDFLAGS) $^ -o $@; $(SIZE) $@
build/LAB2_dot.elf: src/dot.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) $(LDFLAGS) $^ -o $@; $(SIZE) $@
build/LAB2_counter.elf: src/counter.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) $(LDFLAGS) $^ -o $@; $(SIZE) $@
# проверка переносов: старт с 09.57 (перенос в десятки минут) и с 99.57 (переполнение 99.59 -> 00.00)
build/LAB2_counter_carry.elf: src/counter.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) -DSTART_SECONDS=597U $(LDFLAGS) $^ -o $@
build/LAB2_counter_wrap.elf: src/counter.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) -DSTART_SECONDS=5997U $(LDFLAGS) $^ -o $@

build/%.hex: build/%.elf
	$(OBJCOPY) -O ihex $< $@

clean:
	rm -rf build

.PHONY: all clean
