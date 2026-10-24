# Прошивки ПР3: make -> build/*.hex (базовая часть 250 мс, вариант 5: T1 = 90 мс, T2 = 45 мс, диагностические изменения)
CC      = arm-none-eabi-gcc
OBJCOPY = arm-none-eabi-objcopy
SIZE    = arm-none-eabi-size
CFLAGS  = -mcpu=cortex-m3 -mthumb -O0 -g -Wall -Wextra -std=c11 -DSTM32F103xB -Icompat -Icmsis
LDFLAGS = -mcpu=cortex-m3 -mthumb -TSTM32F103C8_FLASH.ld --specs=nano.specs --specs=nosys.specs -Wl,--gc-sections
COMMON  = cmsis/startup_stm32f103xb.s cmsis/system_stm32f1xx.c

NORMAL  = base_250ms:250 v05_T1_90ms:90 v05_T2_45ms:45
DIAGS   = diag_UIE0 diag_NVIC_OFF diag_PSC3999 diag_ARR_PLUS100 diag_CEN0 diag_CEN0_STOP diag_UIF_KEEP
TARGETS = $(foreach n,$(NORMAL),build/PR3_$(word 1,$(subst :, ,$(n))).hex) $(foreach d,$(DIAGS),build/PR3_$(d).hex)

.SECONDARY:
all: $(TARGETS)

build/PR3_base_250ms.elf:  src/main.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) -DTIMER_INTERVAL_MS=250U $(LDFLAGS) $^ -o $@
build/PR3_v05_T1_90ms.elf: src/main.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) -DTIMER_INTERVAL_MS=90U  $(LDFLAGS) $^ -o $@
build/PR3_v05_T2_45ms.elf: src/main.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) -DTIMER_INTERVAL_MS=45U  $(LDFLAGS) $^ -o $@

# диагностические изменения: правка одной строки main.c (T2 = 45 мс), результат — build/diag_*.c
build/diag_UIE0.c: src/main.c
	@mkdir -p build; sed 's|TIM2->DIER \|= TIM_DIER_UIE;|/* DIAG: UIE = 0 */|' $< > $@
build/diag_NVIC_OFF.c: src/main.c
	@mkdir -p build; sed 's|NVIC_EnableIRQ(TIM2_IRQn);|/* DIAG: NVIC выкл. */|' $< > $@
build/diag_PSC3999.c: src/main.c
	@mkdir -p build; sed 's|TIM2->PSC = 7999U;|TIM2->PSC = 3999U;|' $< > $@
build/diag_ARR_PLUS100.c: src/main.c
	@mkdir -p build; sed 's|(uint16_t)(interval_ms - 1U)|(uint16_t)(interval_ms - 1U + 100U)|' $< > $@
build/diag_CEN0.c: src/main.c
	@mkdir -p build; sed 's|TIM2->CR1 \|= TIM_CR1_CEN;|/* DIAG: CEN = 0 */|' $< > $@
# CEN = 0 (вариант 5): бит CEN не устанавливается, счётчик не запускается; CEN0_STOP — счётчик останавливается в работе (CEN сбрасывается в обработчике после 6-го события)
build/diag_CEN0_STOP.c: src/main.c
	@mkdir -p build; sed 's|++g_update_count;|if (++g_update_count == 6U) { TIM2->CR1 \&= ~TIM_CR1_CEN; } /* DIAG: CEN = 0 после 6-го события */|' $< > $@
build/diag_UIF_KEEP.c: src/main.c
	@mkdir -p build; sed 's|TIM2->SR = 0U; |/* DIAG: UIF не очищен */ //|' $< > $@
build/PR3_diag_%.elf: build/diag_%.c $(COMMON)
	$(CC) $(CFLAGS) -DTIMER_INTERVAL_MS=45U $(LDFLAGS) $^ -o $@

build/%.hex: build/%.elf
	$(OBJCOPY) -O ihex $< $@
	@$(SIZE) $< | tail -1

clean:
	rm -rf build
.PHONY: all clean
