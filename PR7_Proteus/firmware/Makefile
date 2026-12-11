# Прошивки ПР7 (АЦП, STM32F103C8): make -> build/*.hex и build/*.elf
# Общая часть: канал 3 (опрос и прерывание); вариант 5: канал 4, опрос; доп. задание: канал 4 со средним по 16.
CC      = arm-none-eabi-gcc
OBJCOPY = arm-none-eabi-objcopy
SIZE    = arm-none-eabi-size
CFLAGS  = -mcpu=cortex-m3 -mthumb -O0 -g -Wall -Wextra -std=c11 -DSTM32F103xB -Icompat -Icmsis
LDFLAGS = -mcpu=cortex-m3 -mthumb -TSTM32F103C8_FLASH.ld --specs=nano.specs --specs=nosys.specs -Wl,--gc-sections
COMMON  = cmsis/startup_stm32f103xb.s cmsis/system_stm32f1xx.c
TARGETS = build/PR7_ch3_poll.hex build/PR7_ch3_irq.hex build/PR7_ch4_poll.hex build/PR7_ch4_avg16.hex

.SECONDARY:
all: $(TARGETS)

build/PR7_ch3_poll.elf: src/main.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) -DADC_CHANNEL=3U -DUSE_ADC_INTERRUPT=0U $(LDFLAGS) $^ -o $@
build/PR7_ch3_irq.elf: src/main.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) -DADC_CHANNEL=3U -DUSE_ADC_INTERRUPT=1U $(LDFLAGS) $^ -o $@
build/PR7_ch4_poll.elf: src/main.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) -DADC_CHANNEL=4U -DUSE_ADC_INTERRUPT=0U $(LDFLAGS) $^ -o $@
build/PR7_ch4_avg16.elf: src/main.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) -DADC_CHANNEL=4U -DUSE_ADC_INTERRUPT=0U -DAVG_N=16U $(LDFLAGS) $^ -o $@

build/%.hex: build/%.elf
	$(OBJCOPY) -O ihex $< $@
	@$(SIZE) $< | tail -1

clean:
	rm -rf build
.PHONY: all clean
